"""Lead scoring service for autonomous sales agent.

Provides predictive lead scoring using multiple factors with explainable
breakdown and confidence scoring.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select, func, and_, or_
from sqlalchemy.orm import Session

from app.database.models import (
    LeadScore,
    Prospect,
    CrmContact,
    CrmInteraction,
    CrmConversion,
    CrmFollowup,
    TargetProfile,
    Project,
)

logger = logging.getLogger(__name__)


class LeadScoringService:
    """Lead scoring service with explainable predictions."""

    def __init__(self, session: Session):
        self.session = session

    def score_lead(
        self,
        project_id: str,
        prospect_id: str,
        contact_id: Optional[str] = None,
        force_rescore: bool = False,
    ) -> LeadScore:
        """Score a lead using multiple factors."""
        # Check if recent score exists
        if not force_rescore:
            existing = self.session.execute(
                select(LeadScore)
                .where(
                    LeadScore.project_id == project_id,
                    LeadScore.prospect_id == prospect_id,
                    LeadScore.scored_at > datetime.now(timezone.utc) - timedelta(hours=24),
                )
                .order_by(LeadScore.scored_at.desc())
            ).scalar_one_or_none()
            if existing:
                return existing

        # Get prospect data
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            raise ValueError("Prospect not found")

        # Get contact data if provided
        contact = None
        if contact_id:
            contact = self.session.execute(
                select(CrmContact).where(
                    CrmContact.id == contact_id,
                    CrmContact.project_id == project_id,
                )
            ).scalar_one_or_none()

        # Get target profile for comparison
        profile = None
        if prospect.target_profile_id:
            profile = self.session.execute(
                select(TargetProfile).where(
                    TargetProfile.id == prospect.target_profile_id,
                    TargetProfile.project_id == project_id,
                )
            ).scalar_one_or_none()

        # Calculate component scores
        industry_fit = self._score_industry_fit(prospect, profile)
        geographic_fit = self._score_geographic_fit(prospect, profile)
        org_characteristics = self._score_org_characteristics(prospect, profile)
        customer_requirements = self._score_customer_requirements(prospect, profile)
        engagement_history = self._score_engagement_history(project_id, prospect_id, contact_id)
        interaction_recency = self._score_interaction_recency(project_id, prospect_id)
        response_behavior = self._score_response_behavior(project_id, prospect_id)
        evidence_quality = self._score_evidence_quality(project_id, prospect_id)
        historical_conversion = self._score_historical_conversion(project_id, prospect_id)

        # Calculate overall score (weighted average)
        weights = {
            "industry_fit": Decimal("0.15"),
            "geographic_fit": Decimal("0.10"),
            "org_characteristics": Decimal("0.15"),
            "customer_requirements": Decimal("0.15"),
            "engagement_history": Decimal("0.15"),
            "interaction_recency": Decimal("0.10"),
            "response_behavior": Decimal("0.10"),
            "evidence_quality": Decimal("0.05"),
            "historical_conversion": Decimal("0.05"),
        }

        scores = {
            "industry_fit": industry_fit,
            "geographic_fit": geographic_fit,
            "org_characteristics": org_characteristics,
            "customer_requirements": customer_requirements,
            "engagement_history": engagement_history,
            "interaction_recency": interaction_recency,
            "response_behavior": response_behavior,
            "evidence_quality": evidence_quality,
            "historical_conversion": historical_conversion,
        }

        # Handle None values
        valid_scores = {k: v for k, v in scores.items() if v is not None}
        total_weight = sum(weights[k] for k in valid_scores)

        if total_weight > 0:
            overall_score = sum(
                scores[k] * weights[k] for k in valid_scores
            ) / total_weight
        else:
            overall_score = Decimal("0")

        # Calculate conversion probability (if sufficient data)
        conversion_prob = self._calculate_conversion_probability(
            project_id, prospect_id, overall_score
        )

        # Determine confidence
        confidence = self._calculate_confidence(scores, prospect, contact)

        # Generate explanation and recommendations
        score_breakdown = self._generate_score_breakdown(scores, weights)
        missing_info = self._identify_missing_information(prospect, contact, profile)
        recommended_action = self._recommend_action(overall_score, confidence, prospect)

        # Create or update lead score
        lead_score = LeadScore(
            project_id=project_id,
            prospect_id=prospect_id,
            contact_id=contact_id,
            industry_fit_score=industry_fit,
            geographic_fit_score=geographic_fit,
            org_characteristics_score=org_characteristics,
            customer_requirements_score=customer_requirements,
            engagement_history_score=engagement_history,
            interaction_recency_score=interaction_recency,
            response_behavior_score=response_behavior,
            evidence_quality_score=evidence_quality,
            historical_conversion_score=historical_conversion,
            overall_score=overall_score,
            conversion_probability=conversion_prob,
            confidence=confidence,
            score_type="deterministic",
            score_breakdown=score_breakdown,
            missing_information=missing_info,
            recommended_action=recommended_action,
        )

        self.session.add(lead_score)
        self.session.commit()
        self.session.refresh(lead_score)

        return lead_score

    def _score_industry_fit(
        self, prospect: Prospect, profile: Optional[TargetProfile]
    ) -> Optional[Decimal]:
        """Score industry fit based on target profile."""
        if not prospect.industry:
            return None

        if not profile or not profile.industries:
            # No profile to compare - give neutral score
            return Decimal("50")

        prospect_industry = prospect.industry.lower()
        target_industries = [i.lower() for i in profile.industries]

        # Check for exact match
        if prospect_industry in target_industries:
            return Decimal("100")

        # Check for partial match
        for target in target_industries:
            if target in prospect_industry or prospect_industry in target:
                return Decimal("75")

        # Check excluded industries
        if profile.excluded_industries:
            excluded = [e.lower() for e in profile.excluded_industries]
            if any(exc in prospect_industry for exc in excluded):
                return Decimal("0")

        return Decimal("25")

    def _score_geographic_fit(
        self, prospect: Prospect, profile: Optional[TargetProfile]
    ) -> Optional[Decimal]:
        """Score geographic fit based on target profile."""
        if not prospect.geography and not prospect.location:
            return None

        if not profile:
            return Decimal("50")

        prospect_geo = (prospect.geography or prospect.location or "").lower()

        # Check target locations
        if profile.locations:
            target_locs = [loc.lower() for loc in profile.locations]
            if prospect_geo in target_locs:
                return Decimal("100")

        # Check geography field
        if profile.geography:
            target_geo = profile.geography.lower()
            if prospect_geo == target_geo or target_geo in prospect_geo:
                return Decimal("100")

        return Decimal("50")

    def _score_org_characteristics(
        self, prospect: Prospect, profile: Optional[TargetProfile]
    ) -> Optional[Decimal]:
        """Score organization characteristics."""
        if not prospect.description and not prospect.metadata_json:
            return None

        score = Decimal("50")

        # Check metadata for organization size, type, etc.
        metadata = prospect.metadata_json or {}

        # Organization size
        org_size = metadata.get("org_size") or metadata.get("company_size")
        if org_size and profile and profile.org_sizes:
            if org_size.lower() in [s.lower() for s in profile.org_sizes]:
                score += Decimal("25")

        # Organization type
        org_type = metadata.get("org_type") or metadata.get("company_type")
        if org_type and profile and profile.target_type:
            if org_type.lower() == profile.target_type.lower():
                score += Decimal("15")

        # Desired characteristics
        if profile and profile.desired_characteristics:
            characteristics = profile.desired_characteristics
            found = sum(
                1 for char in characteristics
                if char.lower() in (prospect.description or "").lower()
            )
            if found > 0:
                score += Decimal(str(min(10, found * 5)))

        return min(score, Decimal("100"))

    def _score_customer_requirements(
        self, prospect: Prospect, profile: Optional[TargetProfile]
    ) -> Optional[Decimal]:
        """Score customer requirements fit."""
        if not profile or not profile.business_needs:
            return None

        needs = profile.business_needs.lower()
        description = (prospect.description or "").lower()

        # Check if prospect description mentions business needs
        need_keywords = needs.split()
        matches = sum(1 for keyword in need_keywords if keyword in description)

        if matches > 0:
            return min(Decimal(str(matches * 20)), Decimal("100"))

        return Decimal("25")

    def _score_engagement_history(
        self,
        project_id: str,
        prospect_id: str,
        contact_id: Optional[str],
    ) -> Optional[Decimal]:
        """Score based on engagement history."""
        # Get interactions
        interactions = self.session.execute(
            select(CrmInteraction).where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
            )
        ).scalars().all()

        if not interactions:
            return Decimal("0")

        # Count positive interactions
        positive_types = {"meeting", "demo", "call"}
        positive_count = sum(
            1 for i in interactions
            if i.interaction_type in positive_types
            and i.direction == "inbound"
        )

        total_count = len(interactions)
        engagement_rate = positive_count / total_count if total_count > 0 else 0

        # Get follow-ups
        followups = self.session.execute(
            select(CrmFollowup).where(
                CrmFollowup.project_id == project_id,
                CrmFollowup.prospect_id == prospect_id,
            )
        ).scalars().all()

        completed_followups = sum(1 for f in followups if f.status == "completed")
        followup_rate = completed_followups / len(followups) if followups else 0

        # Combine scores
        score = Decimal(str(engagement_rate * 60 + followup_rate * 40))
        return min(score, Decimal("100"))

    def _score_interaction_recency(
        self, project_id: str, prospect_id: str
    ) -> Optional[Decimal]:
        """Score based on interaction recency."""
        latest_interaction = self.session.execute(
            select(CrmInteraction)
            .where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
            )
            .order_by(CrmInteraction.occurred_at.desc())
        ).scalar_one_or_none()

        if not latest_interaction:
            return Decimal("0")

        days_since = (datetime.now(timezone.utc) - latest_interaction.occurred_at).days

        # Score based on recency
        if days_since <= 7:
            return Decimal("100")
        elif days_since <= 30:
            return Decimal("75")
        elif days_since <= 90:
            return Decimal("50")
        elif days_since <= 180:
            return Decimal("25")
        else:
            return Decimal("10")

    def _score_response_behavior(
        self, project_id: str, prospect_id: str
    ) -> Optional[Decimal]:
        """Score based on response behavior."""
        # Get outbound messages
        interactions = self.session.execute(
            select(CrmInteraction).where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
                CrmInteraction.direction == "outbound",
            )
        ).scalars().all()

        if not interactions:
            return Decimal("0")

        # Get inbound responses
        inbound = self.session.execute(
            select(CrmInteraction).where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
                CrmInteraction.direction == "inbound",
            )
        ).scalars().all()

        response_rate = len(inbound) / len(interactions) if interactions else 0

        # Score based on response rate and quality
        score = Decimal(str(response_rate * 100))

        # Bonus for positive responses
        positive_keywords = ["interested", "yes", "sounds good", "let's talk", "schedule"]
        positive_responses = sum(
            1 for i in inbound
            if any(kw in (i.summary or "").lower() for kw in positive_keywords)
        )

        if positive_responses > 0:
            score += Decimal(str(min(20, positive_responses * 10)))

        return min(score, Decimal("100"))

    def _score_evidence_quality(
        self, project_id: str, prospect_id: str
    ) -> Optional[Decimal]:
        """Score based on evidence quality."""
        from app.database.models import ProspectEvidence

        evidence = self.session.execute(
            select(ProspectEvidence).where(
                ProspectEvidence.prospect_id == prospect_id,
            )
        ).scalars().all()

        if not evidence:
            return Decimal("0")

        # Score based on evidence count and quality
        score = min(Decimal(str(len(evidence) * 20)), Decimal("100"))

        # Bonus for verified evidence
        verified = sum(1 for e in evidence if e.verification_status == "verified")
        if verified > 0:
            score += Decimal(str(min(30, verified * 15)))

        return min(score, Decimal("100"))

    def _score_historical_conversion(
        self, project_id: str, prospect_id: str
    ) -> Optional[Decimal]:
        """Score based on historical conversion data."""
        # Get past conversions for similar prospects
        conversions = self.session.execute(
            select(CrmConversion).where(
                CrmConversion.project_id == project_id,
                CrmConversion.outcome == "converted",
            )
        ).scalars().all()

        if not conversions:
            return Decimal("50")  # Neutral score if no data

        # Calculate conversion rate
        total_prospects = self.session.execute(
            select(func.count(Prospect.id)).where(
                Prospect.project_id == project_id,
            )
        ).scalar() or 1

        conversion_rate = len(conversions) / total_prospects
        score = Decimal(str(conversion_rate * 100))

        return min(score, Decimal("100"))

    def _calculate_conversion_probability(
        self,
        project_id: str,
        prospect_id: str,
        overall_score: Decimal,
    ) -> Optional[Decimal]:
        """Calculate conversion probability if sufficient data exists."""
        # Get conversion data for similar prospects
        conversions = self.session.execute(
            select(CrmConversion).where(
                CrmConversion.project_id == project_id,
            )
        ).scalars().all()

        if len(conversions) < 10:
            return None  # Insufficient data

        # Calculate base rate
        converted = sum(1 for c in conversions if c.outcome == "converted")
        base_rate = converted / len(conversions)

        # Adjust based on score
        score_factor = float(overall_score) / 100
        adjusted_prob = base_rate * (0.5 + score_factor)

        return Decimal(str(min(adjusted_prob, 1.0)))

    def _calculate_confidence(
        self,
        scores: dict[str, Optional[Decimal]],
        prospect: Prospect,
        contact: Optional[CrmContact],
    ) -> str:
        """Calculate confidence level based on data completeness."""
        # Count available scores
        available_scores = sum(1 for v in scores.values() if v is not None)
        total_scores = len(scores)

        # Check data completeness
        has_industry = prospect.industry is not None
        has_geography = prospect.geography is not None or prospect.location is not None
        has_description = prospect.description is not None
        has_contact = contact is not None and contact.email is not None

        completeness = sum([has_industry, has_geography, has_description, has_contact])

        # Calculate confidence
        score_completeness = available_scores / total_scores
        data_completeness = completeness / 4

        overall_completeness = (score_completeness + data_completeness) / 2

        if overall_completeness >= 0.8:
            return "high"
        elif overall_completeness >= 0.5:
            return "medium"
        else:
            return "low"

    def _generate_score_breakdown(
        self, scores: dict[str, Optional[Decimal]], weights: dict[str, Decimal]
    ) -> dict[str, Any]:
        """Generate explainable score breakdown."""
        breakdown = {}
        for key, score in scores.items():
            if score is not None:
                breakdown[key] = {
                    "score": float(score),
                    "weight": float(weights[key]),
                    "contribution": float(score) * float(weights[key]),
                }
            else:
                breakdown[key] = {
                    "score": None,
                    "weight": float(weights[key]),
                    "contribution": 0,
                    "reason": "insufficient_data",
                }
        return breakdown

    def _identify_missing_information(
        self,
        prospect: Prospect,
        contact: Optional[CrmContact],
        profile: Optional[TargetProfile],
    ) -> list[str]:
        """Identify missing information that would improve scoring."""
        missing = []

        if not prospect.industry:
            missing.append("industry")
        if not prospect.geography and not prospect.location:
            missing.append("geography")
        if not prospect.description:
            missing.append("description")
        if not prospect.website:
            missing.append("website")
        if not contact or not contact.email:
            missing.append("contact_email")
        if not contact or not contact.role:
            missing.append("contact_role")
        if not profile:
            missing.append("target_profile")
        elif not profile.business_needs:
            missing.append("business_needs")

        return missing

    def _recommend_action(
        self,
        overall_score: Decimal,
        confidence: str,
        prospect: Prospect,
    ) -> str:
        """Recommend next action based on score and confidence."""
        score = float(overall_score)

        if score >= 80 and confidence == "high":
            return "priority_outreach"
        elif score >= 60:
            return "personalized_outreach"
        elif score >= 40:
            return "nurture_campaign"
        elif score >= 20:
            return "research_more"
        else:
            return "disqualify_or_archive"

    def get_lead_score(
        self, project_id: str, prospect_id: str
    ) -> Optional[LeadScore]:
        """Get the most recent lead score for a prospect."""
        return self.session.execute(
            select(LeadScore)
            .where(
                LeadScore.project_id == project_id,
                LeadScore.prospect_id == prospect_id,
            )
            .order_by(LeadScore.scored_at.desc())
        ).scalar_one_or_none()

    def list_lead_scores(
        self,
        project_id: str,
        min_score: Optional[float] = None,
        max_score: Optional[float] = None,
        confidence: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[LeadScore], int]:
        """List lead scores with filters."""
        stmt = select(LeadScore).where(LeadScore.project_id == project_id)
        count_stmt = select(func.count(LeadScore.id)).where(
            LeadScore.project_id == project_id
        )

        if min_score is not None:
            stmt = stmt.where(LeadScore.overall_score >= min_score)
            count_stmt = count_stmt.where(LeadScore.overall_score >= min_score)
        if max_score is not None:
            stmt = stmt.where(LeadScore.overall_score <= max_score)
            count_stmt = count_stmt.where(LeadScore.overall_score <= max_score)
        if confidence:
            stmt = stmt.where(LeadScore.confidence == confidence)
            count_stmt = count_stmt.where(LeadScore.confidence == confidence)

        total = self.session.execute(count_stmt).scalar() or 0
        scores = self.session.execute(
            stmt.order_by(LeadScore.overall_score.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return scores, total

    def batch_score_leads(
        self, project_id: str, prospect_ids: Optional[list[str]] = None
    ) -> dict[str, Any]:
        """Score multiple leads in batch."""
        # Get prospects to score
        if prospect_ids:
            prospects = self.session.execute(
                select(Prospect).where(
                    Prospect.project_id == project_id,
                    Prospect.id.in_(prospect_ids),
                )
            ).scalars().all()
        else:
            prospects = self.session.execute(
                select(Prospect).where(Prospect.project_id == project_id)
            ).scalars().all()

        results = []
        errors = []

        for prospect in prospects:
            try:
                score = self.score_lead(project_id, prospect.id)
                results.append({
                    "prospect_id": prospect.id,
                    "score": float(score.overall_score),
                    "confidence": score.confidence,
                    "recommended_action": score.recommended_action,
                })
            except Exception as e:
                errors.append({
                    "prospect_id": prospect.id,
                    "error": str(e),
                })

        return {
            "total": len(prospects),
            "scored": len(results),
            "errors": len(errors),
            "results": results,
            "error_details": errors,
        }
