"""Adversarial Reasoning Engine - challenges assumptions and explores boundaries.

Uses LLM providers to generate alternative interpretations, challenge
assumptions, identify ambiguities, and explore boundary conditions.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    AdversarialAnalysis,
    PolicyDocument,
    ExtractedRule,
    BusinessConstraint,
)
from app.intelligence.providers import get_provider, ModelProviderError
from app.core.config import Settings

logger = logging.getLogger(__name__)


class AdversarialReasoner:
    """Adversarial reasoning engine for boundary analysis."""

    def __init__(self, session: Session, settings: Settings):
        self._session = session
        self._settings = settings

    async def analyze_document(
        self,
        document_id: str,
        analysis_type: str = "alternative_interpretation",
    ) -> AdversarialAnalysis:
        """Perform adversarial analysis on a document.

        Args:
            document_id: ID of the policy document
            analysis_type: Type of analysis to perform

        Returns:
            AdversarialAnalysis record
        """
        document = self._session.get(PolicyDocument, document_id)
        if not document:
            raise ValueError(f"Document {document_id} not found")

        # Get extracted rules
        rules = self._session.scalars(
            select(ExtractedRule).where(
                ExtractedRule.document_id == document_id
            )
        ).all()

        if not rules:
            raise ValueError("No extracted rules found. Analyze document first.")

        # Perform analysis based on type
        if analysis_type == "alternative_interpretation":
            findings = await self._alternative_interpretations(document, rules)
        elif analysis_type == "assumption_challenge":
            findings = await self._challenge_assumptions(document, rules)
        elif analysis_type == "boundary_exploration":
            findings = await self._explore_boundaries(document, rules)
        elif analysis_type == "contradiction_detection":
            findings = await self._detect_contradictions(document, rules)
        else:
            raise ValueError(f"Unknown analysis type: {analysis_type}")

        # Create analysis record
        analysis = AdversarialAnalysis(
            id=str(uuid.uuid4()),
            project_id=document.project_id,
            document_id=document_id,
            analysis_type=analysis_type,
            findings_json=findings,
            confidence=findings.get("confidence", 0.5),
            evidence_refs_json=findings.get("evidence_refs"),
            contradictions_found=findings.get("contradictions_found", 0),
            ambiguities_found=findings.get("ambiguities_found", 0),
            status="completed",
            requires_review=findings.get("requires_review", False),
        )
        self._session.add(analysis)
        self._session.commit()
        self._session.refresh(analysis)
        return analysis

    async def _alternative_interpretations(
        self,
        document: PolicyDocument,
        rules: list[ExtractedRule],
    ) -> dict[str, Any]:
        """Generate alternative interpretations of rules."""
        try:
            provider = get_provider(self._settings)

            # Prepare rules summary
            rules_text = "\n".join([
                f"- [{r.rule_type}] {r.statement} (confidence: {r.confidence}, ambiguity: {r.ambiguity_score})"
                for r in rules[:20]  # Limit to first 20 rules
            ])

            system_prompt = """You are a legal analyst specializing in finding alternative interpretations of rules and policies.

Your task is to:
1. Identify ambiguous language that could have multiple interpretations
2. Generate alternative readings of rules
3. Challenge assumptions about what rules prohibit or permit
4. Explore edge cases and boundary conditions
5. Identify potential loopholes or gaps in the rules

For each interpretation, provide:
- original_statement: the original rule text
- alternative_interpretation: how it could be interpreted differently
- reasoning: why this interpretation is plausible
- confidence: 0.0-1.0 confidence in this interpretation
- evidence: supporting evidence from the document
- requires_review: true if this needs human/legal review

Return JSON with structure:
{
  "interpretations": [...],
  "confidence": 0.0-1.0,
  "contradictions_found": number,
  "ambiguities_found": number,
  "requires_review": boolean,
  "evidence_refs": {...}
}"""

            user_prompt = f"""Document: {document.title}
Type: {document.document_type}

Extracted Rules:
{rules_text}

Analyze these rules for alternative interpretations, ambiguities, and potential loopholes. Return JSON."""

            response = await provider.complete(
                task="adversarial_analysis",
                system=system_prompt,
                user=user_prompt,
                max_tokens=4096,
            )

            return json.loads(response.text)

        except ModelProviderError as e:
            logger.error(f"LLM provider error: {e}")
            return self._fallback_analysis("alternative_interpretation", rules)
        except Exception as e:
            logger.error(f"Analysis error: {e}")
            return self._fallback_analysis("alternative_interpretation", rules)

    async def _challenge_assumptions(
        self,
        document: PolicyDocument,
        rules: list[ExtractedRule],
    ) -> dict[str, Any]:
        """Challenge assumptions about rules and permissions."""
        try:
            provider = get_provider(self._settings)

            rules_text = "\n".join([
                f"- [{r.rule_type}] {r.statement}"
                for r in rules[:20]
            ])

            system_prompt = """You are a critical analyst who challenges assumptions about rules and permissions.

Your task is to:
1. Identify assumptions that may not be justified by the text
2. Question whether rules actually prohibit or permit what is assumed
3. Find cases where rules may not apply as expected
4. Identify overlooked possibilities
5. Generate counterarguments to common interpretations

For each challenge, provide:
- assumption: the assumption being challenged
- counterargument: why the assumption may be wrong
- evidence: evidence from the document
- confidence: 0.0-1.0 confidence in the challenge
- requires_review: true if this needs human/legal review

Return JSON with structure:
{
  "challenges": [...],
  "confidence": 0.0-1.0,
  "contradictions_found": number,
  "ambiguities_found": number,
  "requires_review": boolean,
  "evidence_refs": {...}
}"""

            user_prompt = f"""Document: {document.title}

Rules:
{rules_text}

Challenge assumptions about these rules. What might be misunderstood or misapplied? Return JSON."""

            response = await provider.complete(
                task="adversarial_analysis",
                system=system_prompt,
                user=user_prompt,
                max_tokens=4096,
            )

            return json.loads(response.text)

        except Exception as e:
            logger.error(f"Analysis error: {e}")
            return self._fallback_analysis("assumption_challenge", rules)

    async def _explore_boundaries(
        self,
        document: PolicyDocument,
        rules: list[ExtractedRule],
    ) -> dict[str, Any]:
        """Explore boundary conditions and edge cases."""
        try:
            provider = get_provider(self._settings)

            rules_text = "\n".join([
                f"- [{r.rule_type}] {r.statement}"
                for r in rules[:20]
            ])

            system_prompt = """You are an expert at finding boundary conditions and edge cases in rules.

Your task is to:
1. Identify situations where rules may or may not apply
2. Explore edge cases not explicitly covered
3. Find gaps between different rules
4. Identify conditions that change rule applicability
5. Map the boundaries of what's permitted vs. prohibited

For each boundary, provide:
- boundary_description: description of the boundary condition
- scenario: example scenario
- applicability: when the rule applies vs. doesn't
- confidence: 0.0-1.0 confidence
- requires_review: true if uncertain

Return JSON with structure:
{
  "boundaries": [...],
  "confidence": 0.0-1.0,
  "contradictions_found": number,
  "ambiguities_found": number,
  "requires_review": boolean,
  "evidence_refs": {...}
}"""

            user_prompt = f"""Document: {document.title}

Rules:
{rules_text}

Explore boundary conditions and edge cases. Where might these rules not apply as expected? Return JSON."""

            response = await provider.complete(
                task="adversarial_analysis",
                system=system_prompt,
                user=user_prompt,
                max_tokens=4096,
            )

            return json.loads(response.text)

        except Exception as e:
            logger.error(f"Analysis error: {e}")
            return self._fallback_analysis("boundary_exploration", rules)

    async def _detect_contradictions(
        self,
        document: PolicyDocument,
        rules: list[ExtractedRule],
    ) -> dict[str, Any]:
        """Detect contradictions between rules."""
        try:
            provider = get_provider(self._settings)

            rules_text = "\n".join([
                f"- [{r.rule_type}] {r.statement} (ID: {r.id})"
                for r in rules[:20]
            ])

            system_prompt = """You are an expert at finding contradictions and conflicts in rules.

Your task is to:
1. Identify rules that contradict each other
2. Find situations where two rules cannot both be satisfied
3. Detect conflicting requirements
4. Identify ambiguous language that creates contradictions
5. Map dependency conflicts

For each contradiction, provide:
- rule1_id: ID of first rule
- rule2_id: ID of second rule
- contradiction_description: what's contradictory
- severity: low/medium/high/critical
- resolution_suggestion: how to resolve (if possible)
- confidence: 0.0-1.0 confidence

Return JSON with structure:
{
  "contradictions": [...],
  "confidence": 0.0-1.0,
  "contradictions_found": number,
  "ambiguities_found": number,
  "requires_review": boolean,
  "evidence_refs": {...}
}"""

            user_prompt = f"""Document: {document.title}

Rules:
{rules_text}

Find all contradictions between these rules. Return JSON."""

            response = await provider.complete(
                task="adversarial_analysis",
                system=system_prompt,
                user=user_prompt,
                max_tokens=4096,
            )

            return json.loads(response.text)

        except Exception as e:
            logger.error(f"Analysis error: {e}")
            return self._fallback_analysis("contradiction_detection", rules)

    def _fallback_analysis(
        self,
        analysis_type: str,
        rules: list[ExtractedRule],
    ) -> dict[str, Any]:
        """Fallback analysis when LLM is unavailable."""
        # Simple rule-based analysis
        ambiguities = [r for r in rules if r.ambiguity_score > 0.5]
        low_confidence = [r for r in rules if r.confidence < 0.7]

        return {
            "analysis_type": analysis_type,
            "interpretations": [],
            "challenges": [],
            "boundaries": [],
            "contradictions": [],
            "confidence": 0.3,
            "contradictions_found": 0,
            "ambiguities_found": len(ambiguities),
            "requires_review": len(ambiguities) > 0 or len(low_confidence) > 0,
            "evidence_refs": {
                "rules_analyzed": len(rules),
                "high_ambiguity_rules": len(ambiguities),
                "low_confidence_rules": len(low_confidence),
            },
            "note": "LLM analysis unavailable - used fallback rule-based analysis",
        }

    def get_analysis(self, analysis_id: str) -> Optional[AdversarialAnalysis]:
        """Get an analysis by ID."""
        return self._session.get(AdversarialAnalysis, analysis_id)

    def list_analyses(
        self,
        project_id: str,
        document_id: Optional[str] = None,
        analysis_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AdversarialAnalysis]:
        """List analyses for a project."""
        query = select(AdversarialAnalysis).where(
            AdversarialAnalysis.project_id == project_id
        )
        if document_id:
            query = query.where(AdversarialAnalysis.document_id == document_id)
        if analysis_type:
            query = query.where(AdversarialAnalysis.analysis_type == analysis_type)
        query = query.order_by(AdversarialAnalysis.created_at.desc()).limit(limit).offset(offset)
        return list(self._session.scalars(query).all())
