"""Conversation intelligence service for autonomous sales agent.

Classifies incoming sales responses and routes them appropriately.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.database.models import (
    ConversationIntelligence,
    Prospect,
    CrmContact,
    CrmInteraction,
    CrmFollowup,
    SalesMessage,
)
from app.core.errors import NotFoundError

logger = logging.getLogger(__name__)


class ConversationIntelligenceService:
    """Conversation intelligence service for response classification."""

    def __init__(self, session: Session):
        self.session = session

    def classify_response(
        self,
        project_id: str,
        prospect_id: str,
        original_message: str,
        contact_id: Optional[str] = None,
        message_id: Optional[str] = None,
    ) -> ConversationIntelligence:
        """Classify an incoming response."""
        # Get prospect data
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            raise NotFoundError("Prospect not found")

        # Classify the response
        classification = self._classify_message(original_message)

        # Extract intent and sentiment
        intent = self._extract_intent(original_message)
        sentiment = self._analyze_sentiment(original_message)

        # Determine if human review is needed
        requires_review, review_reason = self._requires_human_review(
            classification, confidence=classification["confidence"]
        )

        # Take appropriate actions
        actions_taken = []
        lifecycle_update = None
        followup_created = False

        if not requires_review:
            actions_taken, lifecycle_update, followup_created = self._take_actions(
                project_id, prospect_id, classification, original_message, contact_id
            )

        # Create conversation intelligence record
        conversation = ConversationIntelligence(
            project_id=project_id,
            prospect_id=prospect_id,
            contact_id=contact_id,
            message_id=message_id,
            response_type=classification["type"],
            confidence=classification["confidence"],
            classification_reasoning=classification["reasoning"],
            original_message=original_message,
            extracted_intent=intent,
            sentiment_score=sentiment,
            requires_human_review=requires_review,
            review_reason=review_reason,
            routed_to="human_review" if requires_review else "automated",
            actions_taken=actions_taken,
            lifecycle_update=lifecycle_update,
            followup_created=followup_created,
        )

        self.session.add(conversation)
        self.session.commit()
        self.session.refresh(conversation)

        return conversation

    def _classify_message(self, message: str) -> dict[str, Any]:
        """Classify a message into response types."""
        message_lower = message.lower()

        # Classification patterns
        patterns = {
            "unsubscribe": [
                r'\bunsubscribe\b', r'\bremove me\b', r'\bstop\b',
                r'\bdo not contact\b', r'\bopt out\b', r'\btake me off\b',
            ],
            "complaint": [
                r'\bcomplaint\b', r'\bunhappy\b', r'\bdisappointed\b',
                r'\bterrible\b', r'\bawful\b', r'\bhorrible\b',
            ],
            "meeting_request": [
                r'\bmeeting\b', r'\bcall\b', r'\bschedule\b', r'\bbook\b',
                r'\bavailable\b', r'\bcalendar\b', r'\bappointment\b',
            ],
            "pricing_inquiry": [
                r'\bprice\b', r'\bcost\b', r'\bpricing\b', r'\bquote\b',
                r'\bbudget\b', r'\bhow much\b', r'\brate\b',
            ],
            "information_request": [
                r'\bmore information\b', r'\bdetails\b', r'\blearn more\b',
                r'\bwhat is\b', r'\bhow does\b', r'\bexplain\b',
            ],
            "positive_interest": [
                r'\binterested\b', r'\byes\b', r'\bsounds good\b',
                r'\blet\'s talk\b', r'\bdefinitely\b', r'\babsolutely\b',
                r'\bgreat\b', r'\bperfect\b',
            ],
            "negative_response": [
                r'\bno\b', r'\bnot interested\b', r'\bpass\b',
                r'\bno thanks\b', r'\bnot now\b', r'\blater\b',
            ],
            "objection": [
                r'\bbut\b', r'\bhowever\b', r'\bconcern\b', r'\bproblem\b',
                r'\bdifficulty\b', r'\bchallenge\b', r'\bissue\b',
            ],
        }

        # Check patterns in order of priority
        for response_type, pattern_list in patterns.items():
            for pattern in pattern_list:
                if re.search(pattern, message_lower):
                    confidence = self._calculate_classification_confidence(
                        message, response_type
                    )
                    return {
                        "type": response_type,
                        "confidence": confidence,
                        "reasoning": f"Matched pattern '{pattern}' for {response_type}",
                    }

        # Default to uncertain
        return {
            "type": "uncertain",
            "confidence": Decimal("0.3"),
            "reasoning": "No clear patterns matched",
        }

    def _calculate_classification_confidence(
        self, message: str, response_type: str
    ) -> Decimal:
        """Calculate confidence score for classification."""
        # Base confidence
        base_confidence = Decimal("0.7")

        # Adjust based on message length
        message_length = len(message.split())
        if message_length < 5:
            base_confidence -= Decimal("0.2")
        elif message_length > 50:
            base_confidence += Decimal("0.1")

        # Adjust based on response type
        high_confidence_types = ["unsubscribe", "complaint", "meeting_request"]
        if response_type in high_confidence_types:
            base_confidence += Decimal("0.1")

        # Ensure confidence is within bounds
        return max(Decimal("0.1"), min(Decimal("0.99"), base_confidence))

    def _extract_intent(self, message: str) -> Optional[str]:
        """Extract the main intent from a message."""
        message_lower = message.lower()

        intent_patterns = {
            "schedule_meeting": ["schedule", "book", "calendar", "appointment"],
            "get_information": ["information", "details", "learn more", "what is"],
            "request_pricing": ["price", "cost", "quote", "how much"],
            "express_interest": ["interested", "yes", "sounds good"],
            "decline": ["no", "not interested", "pass"],
            "unsubscribe": ["unsubscribe", "remove", "stop", "opt out"],
            "complaint": ["complaint", "unhappy", "disappointed"],
        }

        for intent, keywords in intent_patterns.items():
            if any(keyword in message_lower for keyword in keywords):
                return intent

        return None

    def _analyze_sentiment(self, message: str) -> Decimal:
        """Analyze sentiment of a message (simple keyword-based)."""
        message_lower = message.lower()

        positive_words = [
            "good", "great", "excellent", "amazing", "wonderful", "fantastic",
            "love", "like", "interested", "excited", "happy", "pleased",
        ]
        negative_words = [
            "bad", "terrible", "awful", "horrible", "hate", "dislike",
            "unhappy", "disappointed", "frustrated", "annoyed", "angry",
        ]

        positive_count = sum(1 for word in positive_words if word in message_lower)
        negative_count = sum(1 for word in negative_words if word in message_lower)

        total_words = len(message.split())
        if total_words == 0:
            return Decimal("0")

        sentiment_score = (positive_count - negative_count) / total_words
        return Decimal(str(sentiment_score))

    def _requires_human_review(
        self, classification: dict[str, Any], confidence: Decimal
    ) -> tuple[bool, Optional[str]]:
        """Determine if human review is required."""
        response_type = classification["type"]

        # Always require review for certain types
        sensitive_types = ["complaint", "unsubscribe", "uncertain"]
        if response_type in sensitive_types:
            return True, f"Sensitive response type: {response_type}"

        # Require review for low confidence
        if confidence < Decimal("0.5"):
            return True, f"Low classification confidence: {confidence}"

        # Require review for objections (need human judgment)
        if response_type == "objection":
            return True, "Objection requires human judgment"

        return False, None

    def _take_actions(
        self,
        project_id: str,
        prospect_id: str,
        classification: dict[str, Any],
        original_message: str,
        contact_id: Optional[str],
    ) -> tuple[list[str], Optional[str], bool]:
        """Take automated actions based on classification."""
        actions = []
        lifecycle_update = None
        followup_created = False

        response_type = classification["type"]

        # Handle different response types
        if response_type == "positive_interest":
            # Update lifecycle to engaged
            lifecycle_update = "engaged"
            actions.append("lifecycle_updated_to_engaged")

            # Create follow-up for meeting
            self._create_followup(
                project_id, prospect_id, contact_id,
                "Schedule discovery call",
                priority="high",
            )
            followup_created = True
            actions.append("followup_created_for_meeting")

        elif response_type == "meeting_request":
            # Update lifecycle to engaged
            lifecycle_update = "engaged"
            actions.append("lifecycle_updated_to_engaged")

            # Create urgent follow-up
            self._create_followup(
                project_id, prospect_id, contact_id,
                "Confirm meeting time",
                priority="urgent",
            )
            followup_created = True
            actions.append("urgent_followup_created")

        elif response_type == "pricing_inquiry":
            # Create follow-up for pricing discussion
            self._create_followup(
                project_id, prospect_id, contact_id,
                "Provide pricing information",
                priority="high",
            )
            followup_created = True
            actions.append("pricing_followup_created")

        elif response_type == "information_request":
            # Create follow-up to provide information
            self._create_followup(
                project_id, prospect_id, contact_id,
                "Send requested information",
                priority="normal",
            )
            followup_created = True
            actions.append("information_followup_created")

        elif response_type == "negative_response":
            # Update lifecycle to lost or nurture
            lifecycle_update = "lost"
            actions.append("lifecycle_updated_to_lost")

            # Create follow-up for future re-engagement
            self._create_followup(
                project_id, prospect_id, contact_id,
                "Re-engage in 3 months",
                priority="low",
            )
            followup_created = True
            actions.append("reengagement_followup_created")

        elif response_type == "unsubscribe":
            # Update contact metadata to prevent future contact
            if contact_id:
                self._mark_as_unsubscribed(project_id, contact_id)
                actions.append("contact_marked_unsubscribed")

            # Update lifecycle to lost
            lifecycle_update = "lost"
            actions.append("lifecycle_updated_to_lost")

        elif response_type == "objection":
            # Create follow-up to address objection
            self._create_followup(
                project_id, prospect_id, contact_id,
                "Address objection and provide clarification",
                priority="high",
            )
            followup_created = True
            actions.append("objection_followup_created")

        return actions, lifecycle_update, followup_created

    def _create_followup(
        self,
        project_id: str,
        prospect_id: str,
        contact_id: Optional[str],
        action: str,
        priority: str = "normal",
    ) -> None:
        """Create a CRM follow-up."""
        from datetime import timedelta

        followup = CrmFollowup(
            project_id=project_id,
            prospect_id=prospect_id,
            contact_id=contact_id,
            action=action,
            reason="Automated from conversation intelligence",
            priority=priority,
            due_at=datetime.now(timezone.utc) + timedelta(days=1),
            status="pending",
            source="conversation_intelligence",
        )

        self.session.add(followup)
        self.session.commit()

    def _mark_as_unsubscribed(self, project_id: str, contact_id: str) -> None:
        """Mark a contact as unsubscribed."""
        contact = self.session.execute(
            select(CrmContact).where(
                CrmContact.id == contact_id,
                CrmContact.project_id == project_id,
            )
        ).scalar_one_or_none()

        if contact:
            metadata = contact.metadata_json or {}
            metadata["unsubscribed"] = True
            metadata["unsubscribed_at"] = datetime.now(timezone.utc).isoformat()
            contact.metadata_json = metadata
            contact.updated_at = datetime.now(timezone.utc)
            self.session.commit()

    def update_lifecycle(
        self, project_id: str, prospect_id: str, new_status: str
    ) -> bool:
        """Update prospect lifecycle status."""
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            return False

        prospect.lifecycle_status = new_status
        prospect.updated_at = datetime.now(timezone.utc)
        self.session.commit()

        return True

    def get_conversation(
        self, project_id: str, conversation_id: str
    ) -> ConversationIntelligence:
        """Get a conversation intelligence record by ID."""
        conversation = self.session.execute(
            select(ConversationIntelligence).where(
                ConversationIntelligence.id == conversation_id,
                ConversationIntelligence.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not conversation:
            raise NotFoundError("Conversation not found")

        return conversation

    def list_conversations(
        self,
        project_id: str,
        prospect_id: Optional[str] = None,
        response_type: Optional[str] = None,
        requires_review: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ConversationIntelligence], int]:
        """List conversation intelligence records with filters."""
        stmt = select(ConversationIntelligence).where(
            ConversationIntelligence.project_id == project_id
        )
        count_stmt = select(func.count(ConversationIntelligence.id)).where(
            ConversationIntelligence.project_id == project_id
        )

        if prospect_id:
            stmt = stmt.where(ConversationIntelligence.prospect_id == prospect_id)
            count_stmt = count_stmt.where(ConversationIntelligence.prospect_id == prospect_id)
        if response_type:
            stmt = stmt.where(ConversationIntelligence.response_type == response_type)
            count_stmt = count_stmt.where(ConversationIntelligence.response_type == response_type)
        if requires_review is not None:
            stmt = stmt.where(ConversationIntelligence.requires_human_review == requires_review)
            count_stmt = count_stmt.where(ConversationIntelligence.requires_human_review == requires_review)

        total = self.session.execute(count_stmt).scalar() or 0
        conversations = self.session.execute(
            stmt.order_by(ConversationIntelligence.classified_at.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return conversations, total

    def get_conversation_stats(
        self, project_id: str
    ) -> dict[str, Any]:
        """Get conversation intelligence statistics."""
        conversations = self.session.execute(
            select(ConversationIntelligence).where(
                ConversationIntelligence.project_id == project_id
            )
        ).scalars().all()

        stats = {
            "total": len(conversations),
            "by_type": {},
            "requires_review": 0,
            "automated": 0,
            "avg_confidence": 0,
        }

        total_confidence = 0
        for conv in conversations:
            stats["by_type"][conv.response_type] = stats["by_type"].get(conv.response_type, 0) + 1
            total_confidence += float(conv.confidence)

            if conv.requires_human_review:
                stats["requires_review"] += 1
            else:
                stats["automated"] += 1

        if conversations:
            stats["avg_confidence"] = total_confidence / len(conversations)

        return stats
