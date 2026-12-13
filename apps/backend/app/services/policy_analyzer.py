"""Policy Document Analysis - extracts rules, restrictions, and definitions.

Analyzes policy documents, contracts, terms, and technical specifications
to extract structured rules and identify ambiguities.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import PolicyDocument, ExtractedRule
from app.intelligence.providers import get_provider, ModelProviderError
from app.core.config import Settings

logger = logging.getLogger(__name__)


class PolicyAnalyzer:
    """Analyzes policy documents to extract rules and restrictions."""

    # Rule extraction patterns
    RULE_PATTERNS = [
        # Prohibitions
        r"(?:must not|shall not|may not|cannot|prohibited|forbidden|not allowed)",
        # Requirements
        r"(?:must|shall|required|mandatory|obligatory)",
        # Permissions
        r"(?:may|allowed|permitted|can|authorized)",
        # Conditions
        r"(?:if|when|unless|provided that|subject to|except)",
        # Definitions
        r"(?:means|defined as|refers to|hereinafter)",
    ]

    # Ambiguity indicators
    AMBIGUITY_PATTERNS = [
        r"\b(?:reasonable|appropriate|adequate|sufficient|necessary|substantial|material)\b",
        r"\b(?:best efforts|commercially reasonable|good faith|fair and reasonable)\b",
        r"\b(?:as determined by|at the discretion of|in the sole discretion)\b",
        r"\b(?:including but not limited to|such as|for example|e\.g\.)\b",
        r"\b(?:or similar|or equivalent|or comparable)\b",
        r"\b(?:from time to time|as amended|as modified|as updated)\b",
    ]

    def __init__(self, session: Session, settings: Settings):
        self._session = session
        self._settings = settings

    async def analyze_document(
        self,
        document_id: str,
        use_llm: bool = True,
    ) -> dict[str, Any]:
        """Analyze a policy document and extract rules.

        Args:
            document_id: ID of the policy document to analyze
            use_llm: Whether to use LLM for enhanced analysis

        Returns:
            Analysis results with extracted rules
        """
        document = self._session.get(PolicyDocument, document_id)
        if not document:
            raise ValueError(f"Document {document_id} not found")

        # Mark as analyzing
        document.analysis_status = "analyzing"
        self._session.commit()

        try:
            # Extract text content
            content = document.content_text

            # Basic text analysis
            rules = self._extract_rules_basic(content, document)

            # LLM-enhanced analysis if enabled
            if use_llm:
                llm_rules = await self._extract_rules_llm(document, content)
                rules.extend(llm_rules)

            # Analyze ambiguities
            ambiguities = self._detect_ambiguities(content, rules)

            # Create extracted rule records
            created_rules = self._create_rule_records(document, rules, ambiguities)

            # Update document status
            document.analysis_status = "completed"
            document.analysis_completed_at = datetime.now(timezone.utc)

            self._session.commit()

            return {
                "document_id": document_id,
                "status": "completed",
                "rules_extracted": len(created_rules),
                "ambiguities_found": len(ambiguities),
                "rule_ids": [r.id for r in created_rules],
            }

        except Exception as e:
            document.analysis_status = "failed"
            self._session.commit()
            raise

    def _extract_rules_basic(
        self,
        content: str,
        document: PolicyDocument,
    ) -> list[dict[str, Any]]:
        """Extract rules using pattern matching."""
        rules = []
        lines = content.split("\n")

        for i, line in enumerate(lines):
            line = line.strip()
            if not line or len(line) < 10:
                continue

            # Check for rule patterns
            for pattern in self.RULE_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    rule_type = self._classify_rule_type(line)
                    confidence = self._calculate_confidence(line)
                    ambiguity = self._calculate_ambiguity(line)

                    rules.append({
                        "rule_type": rule_type,
                        "statement": line[:500],  # Truncate long lines
                        "original_text": line,
                        "section": self._extract_section(lines, i),
                        "paragraph": i,
                        "confidence": confidence,
                        "ambiguity_score": ambiguity,
                        "requires_review": ambiguity > 0.5 or confidence < 0.7,
                    })
                    break

        return rules

    async def _extract_rules_llm(
        self,
        document: PolicyDocument,
        content: str,
    ) -> list[dict[str, Any]]:
        """Extract rules using LLM analysis."""
        try:
            provider = get_provider(self._settings)

            # Truncate content if too long
            max_content = 8000
            if len(content) > max_content:
                content = content[:max_content] + "\n\n[Content truncated...]"

            system_prompt = """You are a legal document analyzer. Extract rules, restrictions, definitions, exceptions, conditions, and permission requirements from the provided document.

For each extracted item, provide:
- rule_type: one of [rule, restriction, definition, exception, condition, scope, dependency, permission_req]
- statement: clear summary of the rule
- original_text: exact quote from document
- section: section heading if identifiable
- confidence: 0.0-1.0 confidence in extraction
- ambiguity_score: 0.0-1.0 ambiguity level
- requires_review: true if human review needed

Return JSON array of extracted rules. Focus on actionable rules, not general statements."""

            user_prompt = f"""Document Title: {document.title}
Document Type: {document.document_type}

Content:
{content}

Extract all rules, restrictions, definitions, exceptions, conditions, and permission requirements. Return as JSON array."""

            response = await provider.complete(
                task="policy_analysis",
                system=system_prompt,
                user=user_prompt,
                max_tokens=4096,
            )

            # Parse LLM response
            try:
                rules = json.loads(response.text)
                if isinstance(rules, list):
                    return rules
            except json.JSONDecodeError:
                logger.warning("Failed to parse LLM response as JSON")

            return []

        except ModelProviderError as e:
            logger.error(f"LLM provider error: {e}")
            return []
        except Exception as e:
            logger.error(f"LLM analysis error: {e}")
            return []

    def _classify_rule_type(self, text: str) -> str:
        """Classify the type of rule."""
        text_lower = text.lower()

        if any(word in text_lower for word in ["definition", "means", "refers to"]):
            return "definition"
        elif any(word in text_lower for word in ["exception", "exempt", "unless", "except"]):
            return "exception"
        elif any(word in text_lower for word in ["if", "when", "provided that", "subject to"]):
            return "condition"
        elif any(word in text_lower for word in ["must not", "shall not", "prohibited", "forbidden"]):
            return "restriction"
        elif any(word in text_lower for word in ["must", "shall", "required", "mandatory"]):
            return "rule"
        elif any(word in text_lower for word in ["may", "allowed", "permitted", "can"]):
            return "permission_req"
        else:
            return "rule"

    def _calculate_confidence(self, text: str) -> float:
        """Calculate confidence score for extracted rule."""
        # Higher confidence for clear, specific statements
        confidence = 0.5

        # Boost for specific language
        if any(word in text.lower() for word in ["must", "shall", "required", "prohibited"]):
            confidence += 0.2

        # Boost for numeric/specific references
        if re.search(r"\d+", text):
            confidence += 0.1

        # Reduce for vague language
        if any(word in text.lower() for word in ["reasonable", "appropriate", "adequate"]):
            confidence -= 0.2

        return min(max(confidence, 0.0), 1.0)

    def _calculate_ambiguity(self, text: str) -> float:
        """Calculate ambiguity score for text."""
        ambiguity = 0.0

        for pattern in self.AMBIGUITY_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                ambiguity += 0.2

        # Additional ambiguity indicators
        if "?" in text:
            ambiguity += 0.1
        if "or" in text.lower() and "and" not in text.lower():
            ambiguity += 0.1
        if len(text.split()) > 50:  # Long complex sentences
            ambiguity += 0.1

        return min(ambiguity, 1.0)

    def _detect_ambiguities(
        self,
        content: str,
        rules: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Detect ambiguities in the document."""
        ambiguities = []

        # Check for contradictory rules
        prohibitions = [r for r in rules if r["rule_type"] == "restriction"]
        permissions = [r for r in rules if r["rule_type"] == "permission_req"]

        # Simple contradiction detection
        for prohibition in prohibitions:
            for permission in permissions:
                # Check if they reference similar concepts
                if self._rules_conflict(prohibition, permission):
                    ambiguities.append({
                        "type": "contradiction",
                        "description": f"Potential contradiction between prohibition and permission",
                        "rule1": prohibition["statement"][:100],
                        "rule2": permission["statement"][:100],
                        "severity": "high",
                    })

        # Check for undefined terms
        defined_terms = set()
        for rule in rules:
            if rule["rule_type"] == "definition":
                # Extract defined term
                match = re.search(r'"([^"]+)"', rule["original_text"])
                if match:
                    defined_terms.add(match.group(1).lower())

        # Look for terms that might need definition
        for rule in rules:
            if rule["ambiguity_score"] > 0.5:
                ambiguities.append({
                    "type": "undefined_term",
                    "description": f"Ambiguous term in: {rule['statement'][:100]}",
                    "rule_id": rule.get("id"),
                    "severity": "medium",
                })

        return ambiguities

    def _rules_conflict(self, rule1: dict, rule2: dict) -> bool:
        """Check if two rules potentially conflict."""
        # Simple heuristic: check for opposing language
        text1 = rule1["original_text"].lower()
        text2 = rule2["original_text"].lower()

        # Look for same subject with opposite actions
        prohibitions = ["not", "prohibited", "forbidden", "cannot"]
        permissions = ["may", "allowed", "permitted", "can"]

        has_prohibition = any(p in text1 for p in prohibitions)
        has_permission = any(p in text2 for p in permissions)

        return has_prohibition and has_permission

    def _extract_section(self, lines: list[str], line_index: int) -> Optional[str]:
        """Extract section heading for a line."""
        # Look backwards for section headers
        for i in range(line_index, max(0, line_index - 20), -1):
            line = lines[i].strip()
            # Check for common section patterns
            if re.match(r'^(?:section|article|clause|part|chapter)\s+\d+', line, re.IGNORECASE):
                return line[:200]
            if re.match(r'^\d+\.\s+', line):
                return line[:200]
            if line.endswith(":") and len(line) < 100:
                return line[:-1]
        return None

    def _create_rule_records(
        self,
        document: PolicyDocument,
        rules: list[dict[str, Any]],
        ambiguities: list[dict[str, Any]],
    ) -> list[ExtractedRule]:
        """Create ExtractedRule records in database."""
        created_rules = []

        for rule_data in rules:
            rule = ExtractedRule(
                id=str(uuid.uuid4()),
                document_id=document.id,
                project_id=document.project_id,
                rule_type=rule_data["rule_type"],
                statement=rule_data["statement"],
                original_text=rule_data["original_text"],
                section=rule_data.get("section"),
                paragraph=rule_data.get("paragraph"),
                confidence=rule_data["confidence"],
                ambiguity_score=rule_data["ambiguity_score"],
                requires_review=rule_data["requires_review"],
                related_rules_json={
                    "ambiguities": [a for a in ambiguities if a.get("rule_id") == rule_data.get("id")]
                } if ambiguities else None,
            )
            self._session.add(rule)
            created_rules.append(rule)

        return created_rules

    def create_document(
        self,
        project_id: str,
        title: str,
        content_text: str,
        document_type: str = "policy",
        source_url: Optional[str] = None,
        source_name: Optional[str] = None,
    ) -> PolicyDocument:
        """Create a new policy document."""
        content_hash = hashlib.sha256(content_text.encode()).hexdigest()

        document = PolicyDocument(
            id=str(uuid.uuid4()),
            project_id=project_id,
            title=title,
            document_type=document_type,
            source_url=source_url,
            source_name=source_name,
            content_text=content_text,
            content_hash=content_hash,
            analysis_status="pending",
        )
        self._session.add(document)
        self._session.commit()
        self._session.refresh(document)
        return document

    def get_document(self, document_id: str) -> Optional[PolicyDocument]:
        """Get a policy document by ID."""
        return self._session.get(PolicyDocument, document_id)

    def list_documents(
        self,
        project_id: str,
        document_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[PolicyDocument]:
        """List policy documents for a project."""
        query = select(PolicyDocument).where(
            PolicyDocument.project_id == project_id
        )

        if document_type:
            query = query.where(PolicyDocument.document_type == document_type)
        if status:
            query = query.where(PolicyDocument.analysis_status == status)

        query = query.order_by(PolicyDocument.created_at.desc()).limit(limit).offset(offset)
        return list(self._session.scalars(query).all())

    def get_extracted_rules(
        self,
        document_id: str,
        rule_type: Optional[str] = None,
    ) -> list[ExtractedRule]:
        """Get extracted rules for a document."""
        query = select(ExtractedRule).where(
            ExtractedRule.document_id == document_id
        )
        if rule_type:
            query = query.where(ExtractedRule.rule_type == rule_type)
        query = query.order_by(ExtractedRule.created_at)
        return list(self._session.scalars(query).all())
