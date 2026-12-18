"""Sales personalization service for autonomous sales agent.

Generates personalized sales messages using LLM infrastructure with
verification and safety checks.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    SalesMessage,
    Prospect,
    CrmContact,
    CrmOrganization,
    Project,
    TargetProfile,
)
from app.core.config import get_settings
from app.core.errors import NotFoundError, UnprocessableEntityError as ValidationError

logger = logging.getLogger(__name__)


class SalesPersonalizationService:
    """Sales personalization service with LLM integration."""

    def __init__(self, session: Session):
        self.session = session
        self.settings = get_settings()

    async def generate_personalized_message(
        self,
        project_id: str,
        prospect_id: str,
        message_type: str,
        contact_id: Optional[str] = None,
        campaign_id: Optional[str] = None,
        experiment_id: Optional[str] = None,
        variant_id: Optional[str] = None,
        experiment_group: Optional[str] = None,
        context: Optional[dict[str, Any]] = None,
        use_llm: bool = True,
    ) -> SalesMessage:
        """Generate a personalized sales message."""
        # Get prospect data
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            raise NotFoundError("Prospect not found")

        # Get contact data
        contact = None
        if contact_id:
            contact = self.session.execute(
                select(CrmContact).where(
                    CrmContact.id == contact_id,
                    CrmContact.project_id == project_id,
                )
            ).scalar_one_or_none()

        # Get organization data
        organization = None
        if contact and contact.organization_id:
            organization = self.session.execute(
                select(CrmOrganization).where(
                    CrmOrganization.id == contact.organization_id,
                    CrmOrganization.project_id == project_id,
                )
            ).scalar_one_or_none()

        # Get project data
        project = self.session.execute(
            select(Project).where(Project.id == project_id)
        ).scalar_one_or_none()

        # Get target profile
        profile = None
        if prospect.target_profile_id:
            profile = self.session.execute(
                select(TargetProfile).where(
                    TargetProfile.id == prospect.target_profile_id,
                    TargetProfile.project_id == project_id,
                )
            ).scalar_one_or_none()

        # Build personalization context
        personalization_context = self._build_personalization_context(
            prospect, contact, organization, project, profile, context
        )

        # Generate message content
        if use_llm:
            message_content = await self._generate_with_llm(
                message_type, personalization_context, project
            )
        else:
            message_content = self._generate_with_template(
                message_type, personalization_context, project
            )

        # Verify message
        verification_result = self._verify_message(
            message_content, personalization_context
        )

        # Create sales message record
        sales_message = SalesMessage(
            project_id=project_id,
            prospect_id=prospect_id,
            contact_id=contact_id,
            campaign_id=campaign_id,
            experiment_id=experiment_id,
            message_type=message_type,
            subject=message_content.get("subject"),
            body=message_content.get("body"),
            personalization_factors={
                "factors": personalization_context.get("factors_used") or []
            },
            verification_status=verification_result["status"],
            verification_issues=verification_result.get("issues"),
            accuracy_score=verification_result.get("accuracy_score"),
            relevance_score=verification_result.get("relevance_score"),
            variant_id=variant_id,
            experiment_group=experiment_group,
            status="draft",
            created_by="system",
        )

        self.session.add(sales_message)
        self.session.commit()
        self.session.refresh(sales_message)

        return sales_message

    def _build_personalization_context(
        self,
        prospect: Prospect,
        contact: Optional[CrmContact],
        organization: Optional[CrmOrganization],
        project: Optional[Project],
        profile: Optional[TargetProfile],
        additional_context: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        """Build personalization context from available data."""
        context = {
            "prospect": {
                "name": prospect.name,
                "industry": prospect.industry,
                "geography": prospect.geography,
                "location": prospect.location,
                "description": prospect.description,
                "website": prospect.website,
                "qualification_score": prospect.qualification_score,
                "lifecycle_status": prospect.lifecycle_status,
            },
            "contact": {
                "name": contact.name if contact else None,
                "role": contact.role if contact else None,
                "email": contact.email if contact else None,
            },
            "organization": {
                "name": organization.name if organization else None,
                "industry": organization.industry if organization else None,
                "website": organization.website if organization else None,
                "description": organization.description if organization else None,
            },
            "project": {
                "name": project.name if project else None,
                "description": project.description if project else None,
            },
            "profile": {
                "target_audience": profile.target_audience if profile else None,
                "business_needs": profile.business_needs if profile else None,
                "industries": profile.industries if profile else None,
            },
            "factors_used": [],
        }

        # Track which factors were used
        if prospect.industry:
            context["factors_used"].append("industry")
        if prospect.geography or prospect.location:
            context["factors_used"].append("geography")
        if prospect.description:
            context["factors_used"].append("description")
        if contact and contact.name:
            context["factors_used"].append("contact_name")
        if contact and contact.role:
            context["factors_used"].append("contact_role")
        if organization and organization.name:
            context["factors_used"].append("organization")
        if project and project.name:
            context["factors_used"].append("project_name")

        # Add additional context
        if additional_context:
            context.update(additional_context)

        return context

    async def _generate_with_llm(
        self,
        message_type: str,
        context: dict[str, Any],
        project: Optional[Project],
    ) -> dict[str, Any]:
        """Generate message using LLM."""
        try:
            from app.intelligence.providers import get_provider

            provider = get_provider(self.settings)

            # Build prompt
            system_prompt = self._build_system_prompt(message_type)
            user_prompt = self._build_user_prompt(message_type, context, project)

            # Call LLM
            response = await provider.complete(
                task="sales_personalization",
                system=system_prompt,
                user=user_prompt,
                max_tokens=800,
                timeout=30,
            )

            # Parse response
            text = getattr(response, "text", str(response))
            return self._parse_llm_response(text, message_type)

        except Exception as e:
            logger.warning(f"LLM generation failed: {e}")
            return self._generate_with_template(message_type, context, project)

    def _build_system_prompt(self, message_type: str) -> str:
        """Build system prompt for LLM."""
        base_prompt = """You are an expert sales copywriter. Generate personalized, honest outreach messages.

Rules:
- Never invent facts, statistics, or relationships
- Use only verified information provided
- Maintain professional, respectful tone
- Keep messages concise and actionable
- Include clear call-to-action
- Respect recipient's time and privacy

Return JSON format:
{"subject": "email subject", "body": "message body"}"""

        type_prompts = {
            "initial_outreach": "This is an initial outreach message to introduce your product/service.",
            "followup": "This is a follow-up message to continue a conversation.",
            "meeting_request": "This is a meeting request message.",
            "proposal": "This is a proposal or offer message.",
            "reengagement": "This is a re-engagement message for a cold lead.",
        }

        return f"{base_prompt}\n\n{type_prompts.get(message_type, '')}"

    def _build_user_prompt(
        self,
        message_type: str,
        context: dict[str, Any],
        project: Optional[Project],
    ) -> str:
        """Build user prompt for LLM."""
        prospect = context.get("prospect", {})
        contact = context.get("contact", {})
        organization = context.get("organization", {})
        project_info = context.get("project", {})

        def _v(d: dict, key: str, default: str = "Unknown") -> str:
            val = d.get(key)
            return str(val) if val not in (None, "") else default

        prompt = f"""Generate a {message_type} message with the following context:

Recipient Information:
- Name: {_v(contact, 'name')}
- Role: {_v(contact, 'role')}
- Organization: {_v(organization, 'name')}
- Industry: {_v(prospect, 'industry')}
- Location: {_v(prospect, 'geography')}

Company Information:
- Product/Service: {_v(project_info, 'name')}
- Description: {_v(project_info, 'description')}

Prospect Context:
- Description: {_v(prospect, 'description')}
- Qualification Score: {_v(prospect, 'qualification_score')}
- Lifecycle Stage: {_v(prospect, 'lifecycle_status')}

Personalization Factors Available: {', '.join(context.get('factors_used', []))}

Please generate a personalized message that:
1. Addresses the recipient by name if available
2. References their industry/location if relevant
3. Explains how your product/service can help them
4. Includes a clear call-to-action
5. Maintains a professional, respectful tone
"""

        return prompt

    def _parse_llm_response(
        self, text: str, message_type: str
    ) -> dict[str, Any]:
        """Parse LLM response to extract subject and body."""
        try:
            # Try to find JSON in response
            json_match = re.search(r'\{.*\}', text, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())
                return {
                    "subject": data.get("subject", ""),
                    "body": data.get("body", ""),
                }
        except Exception as e:
            logger.warning(f"Failed to parse LLM response: {e}")

        # Fallback: use entire text as body
        return {
            "subject": f"{message_type.replace('_', ' ').title()}",
            "body": text,
        }

    def _generate_with_template(
        self,
        message_type: str,
        context: dict[str, Any],
        project: Optional[Project],
    ) -> dict[str, Any]:
        """Generate message using templates (fallback)."""
        prospect = context.get("prospect", {})
        contact = context.get("contact", {})
        organization = context.get("organization", {})
        project_info = context.get("project", {})

        # Get recipient name (context values may be present-but-None)
        recipient_name = contact.get("name") or "there"
        if " " in recipient_name:
            recipient_name = recipient_name.split()[0]

        # Get organization name, falling back to the prospect itself
        org_name = (
            organization.get("name")
            or prospect.get("name")
            or "your organization"
        )

        # Get product name
        product_name = project_info.get("name") or "our product"

        # Get industry
        industry = (
            prospect.get("industry")
            or prospect.get("geography")
            or "your industry"
        )

        templates = {
            "initial_outreach": {
                "subject": f"{product_name} for {org_name}",
                "body": f"""Hi {recipient_name},

I hope this message finds you well. I'm reaching out because {product_name} has helped organizations in {industry} achieve their goals.

{product_name} is designed to help teams like yours with:
- Streamlined workflows
- Better collaboration
- Increased productivity

Would you be open to a brief conversation to see if this might be a good fit for {org_name}?

Best regards,
The {product_name} Team""",
            },
            "followup": {
                "subject": f"Following up: {product_name}",
                "body": f"""Hi {recipient_name},

I wanted to follow up on my previous message about {product_name}. I understand you're busy, so I'll keep this brief.

{product_name} has been helping organizations in {industry} improve their operations. I'd love to show you how it might benefit {org_name}.

Would you have 15 minutes this week for a quick call?

Best regards,
The {product_name} Team""",
            },
            "meeting_request": {
                "subject": f"Meeting request: {product_name} for {org_name}",
                "body": f"""Hi {recipient_name},

I'd like to schedule a meeting to discuss how {product_name} can help {org_name} achieve its goals.

Based on your industry ({industry}), I believe we could provide significant value through:
- Improved efficiency
- Better team collaboration
- Scalable solutions

Would you be available for a 30-minute call next week? I'm flexible with timing.

Looking forward to connecting.

Best regards,
The {product_name} Team""",
            },
            "proposal": {
                "subject": f"Proposal: {product_name} for {org_name}",
                "body": f"""Hi {recipient_name},

Thank you for your interest in {product_name}. Based on our conversation, I've prepared a proposal tailored to {org_name}'s needs.

{product_name} offers:
- Comprehensive solution for {industry} challenges
- Scalable implementation
- Ongoing support and training

I'd love to walk you through the details and answer any questions you may have.

Would you like to schedule a call to review the proposal?

Best regards,
The {product_name} Team""",
            },
            "reengagement": {
                "subject": f"Reconnecting: {product_name} for {org_name}",
                "body": f"""Hi {recipient_name},

I hope you're doing well. It's been a while since we last connected, and I wanted to reach out again.

{product_name} has evolved significantly, and I believe it could now be even more valuable for {org_name} in {industry}.

Would you be interested in learning about the latest updates and how they might benefit your team?

Best regards,
The {product_name} Team""",
            },
        }

        template = templates.get(message_type, templates["initial_outreach"])
        return template

    def _verify_message(
        self,
        message_content: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Verify message for accuracy, relevance, and safety."""
        subject = message_content.get("subject", "")
        body = message_content.get("body", "")
        issues = []

        # Check for required elements
        if not subject:
            issues.append("missing_subject")
        if not body:
            issues.append("missing_body")

        # Check for personal information exposure
        sensitive_patterns = [
            r'\b\d{3}-\d{2}-\d{4}\b',  # SSN
            r'\b\d{16}\b',  # Credit card
            r'\bpassword\b',
            r'\bsecret\b',
            r'\btoken\b',
        ]

        for pattern in sensitive_patterns:
            if re.search(pattern, body, re.IGNORECASE):
                issues.append("potential_sensitive_data")
                break

        # Check for unsupported claims
        unsupported_claims = [
            r'\bguaranteed\b',
            r'\b100%\b',
            r'\balways\b',
            r'\bnever\b',
            r'\bbest\b',
            r'\bperfect\b',
        ]

        for pattern in unsupported_claims:
            if re.search(pattern, body, re.IGNORECASE):
                issues.append("unsupported_claim")
                break

        # Check for appropriate tone
        if len(body) > 5000:
            issues.append("message_too_long")
        if len(body) < 50:
            issues.append("message_too_short")

        # Calculate scores
        accuracy_score = Decimal("100")
        relevance_score = Decimal("80")

        # Reduce scores based on issues
        if issues:
            accuracy_score -= Decimal(str(len(issues) * 10))
            relevance_score -= Decimal(str(len(issues) * 5))

        accuracy_score = max(accuracy_score, Decimal("0"))
        relevance_score = max(relevance_score, Decimal("0"))

        # Determine verification status
        if not issues:
            status = "verified"
        elif any("sensitive" in i or "unsupported" in i for i in issues):
            status = "needs_review"
        else:
            status = "failed"

        return {
            "status": status,
            "issues": issues,
            "accuracy_score": accuracy_score,
            "relevance_score": relevance_score,
        }

    def approve_message(self, project_id: str, message_id: str) -> SalesMessage:
        """Approve a sales message for sending."""
        message = self.session.execute(
            select(SalesMessage).where(
                SalesMessage.id == message_id,
                SalesMessage.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not message:
            raise NotFoundError("Message not found")

        if message.verification_status != "verified":
            raise ValidationError("Message must be verified before approval")

        message.status = "approved"
        message.updated_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(message)

        return message

    def get_message(self, project_id: str, message_id: str) -> SalesMessage:
        """Get a sales message by ID."""
        message = self.session.execute(
            select(SalesMessage).where(
                SalesMessage.id == message_id,
                SalesMessage.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not message:
            raise NotFoundError("Message not found")

        return message

    def list_messages(
        self,
        project_id: str,
        prospect_id: Optional[str] = None,
        message_type: Optional[str] = None,
        status: Optional[str] = None,
        verification_status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SalesMessage], int]:
        """List sales messages with filters."""
        from sqlalchemy import func

        stmt = select(SalesMessage).where(SalesMessage.project_id == project_id)
        count_stmt = select(func.count(SalesMessage.id)).where(
            SalesMessage.project_id == project_id
        )

        if prospect_id:
            stmt = stmt.where(SalesMessage.prospect_id == prospect_id)
            count_stmt = count_stmt.where(SalesMessage.prospect_id == prospect_id)
        if message_type:
            stmt = stmt.where(SalesMessage.message_type == message_type)
            count_stmt = count_stmt.where(SalesMessage.message_type == message_type)
        if status:
            stmt = stmt.where(SalesMessage.status == status)
            count_stmt = count_stmt.where(SalesMessage.status == status)
        if verification_status:
            stmt = stmt.where(SalesMessage.verification_status == verification_status)
            count_stmt = count_stmt.where(SalesMessage.verification_status == verification_status)

        total = self.session.execute(count_stmt).scalar() or 0
        messages = self.session.execute(
            stmt.order_by(SalesMessage.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return messages, total
