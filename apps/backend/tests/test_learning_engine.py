"""Tests for the learning engine components."""

import pytest
from datetime import datetime, timezone
from unittest.mock import Mock, MagicMock, patch

from app.services.evaluation_engine import EvaluationEngine
from app.services.reflection_engine import ReflectionEngine
from app.services.prompt_manager import PromptManager
from app.services.tool_synthesizer import ToolSynthesizer
from app.database.models import (
    Job,
    Experiment,
    TaskEvaluation,
    Reflection,
    PromptTemplate,
    PromptVersion,
    ToolDefinition,
    LearningRecord,
)


class MockSession:
    """Mock database session for testing."""
    def __init__(self):
        self.added = []
        self.committed = False

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed = True

    def execute(self, query):
        # Return mock results
        mock_result = Mock()
        mock_result.scalar_one_or_none = Mock(return_value=None)
        mock_result.scalar = Mock(return_value=None)
        mock_result.scalars = Mock(return_value=Mock(all=Mock(return_value=[])))
        return mock_result

    def scalar(self, query):
        return None

    def scalar_one_or_none(self, query):
        return None


class TestEvaluationEngine:
    """Test evaluation engine."""

    def test_evaluate_job_success(self):
        """Test job evaluation."""
        session = MockSession()
        engine = EvaluationEngine(session)

        # Create mock job
        job = Mock(spec=Job)
        job.id = "job-123"
        job.project_id = "proj-123"
        job.status = "completed"
        job.job_type = "prospect_discovery"
        job.attempt_count = 1
        job.max_attempts = 3
        job.last_error = None
        job.result_json = {"quality_score": 0.9}
        job.started_at = datetime.now(timezone.utc)
        job.completed_at = datetime.now(timezone.utc)
        job.created_at = datetime.now(timezone.utc)

        evaluation = engine.evaluate_job(job, "proj-123")

        assert evaluation.evaluation_type == "job"
        assert evaluation.target_id == job.id
        assert evaluation.overall_score >= 0.0
        assert evaluation.overall_score <= 1.0
        assert evaluation.confidence >= 0.0
        assert evaluation.confidence <= 1.0

    def test_evaluate_job_failure(self):
        """Test failed job evaluation."""
        session = MockSession()
        engine = EvaluationEngine(session)

        job = Mock(spec=Job)
        job.id = "job-456"
        job.project_id = "proj-123"
        job.status = "failed"
        job.job_type = "campaign_send"
        job.attempt_count = 3
        job.max_attempts = 3
        job.last_error = "Connection timeout"
        job.result_json = None
        job.started_at = datetime.now(timezone.utc)
        job.completed_at = datetime.now(timezone.utc)
        job.created_at = datetime.now(timezone.utc)

        evaluation = engine.evaluate_job(job, "proj-123")

        assert evaluation.evaluation_type == "job"
        assert evaluation.overall_score < 0.5  # Failed job should have low score

    def test_evaluate_experiment(self):
        """Test experiment evaluation."""
        session = MockSession()
        engine = EvaluationEngine(session)

        experiment = Mock(spec=Experiment)
        experiment.id = "exp-123"
        experiment.project_id = "proj-123"
        experiment.status = "completed"
        experiment.name = "Test Experiment"
        experiment.success_criteria_json = {"target": 100}
        experiment.started_at = datetime.now(timezone.utc)

        evaluation = engine.evaluate_experiment(experiment, "proj-123")

        assert evaluation.evaluation_type == "experiment"
        assert evaluation.target_id == experiment.id


class TestReflectionEngine:
    """Test reflection engine."""

    def test_create_reflection(self):
        """Test reflection creation."""
        session = MockSession()
        engine = ReflectionEngine(session)

        reflection = engine.create_reflection(
            project_id="proj-123",
            trigger_type="job_completion",
            trigger_id="job-123",
            expected_outcome="Success",
            actual_outcome="Failure",
        )

        assert reflection.project_id == "proj-123"
        assert reflection.trigger_type == "job_completion"
        assert reflection.trigger_id == "job-123"
        assert reflection.status == "pending"

    def test_reflection_analysis(self):
        """Test reflection analysis."""
        session = MockSession()
        engine = ReflectionEngine(session)

        analysis = engine._analyze_reflection(
            expected_outcome="Task should succeed",
            actual_outcome="Task failed with timeout",
            evaluation=None,
        )

        assert "failure_causes" in analysis
        assert "success_factors" in analysis
        assert "improvement_opportunities" in analysis
        assert "reusable_lessons" in analysis
        assert "confidence" in analysis

    def test_extract_lessons(self):
        """Test lesson extraction."""
        session = MockSession()
        engine = ReflectionEngine(session)

        reflection = Mock(spec=Reflection)
        reflection.reusable_lessons_json = [
            {"lesson": "Always validate input", "context": "Bad input caused failure", "confidence": 0.8}
        ]
        reflection.failure_causes_json = [
            {"cause": "timeout", "evidence": "Task timed out", "confidence": 0.9}
        ]
        reflection.improvement_opportunities_json = [
            {"opportunity": "add_timeout", "description": "Add timeout handling", "priority": "high"}
        ]

        lessons = engine._extract_lessons(reflection)

        assert len(lessons) > 0
        assert any(l["type"] == "reusable_lesson" for l in lessons)
        assert any(l["type"] == "failure_avoidance" for l in lessons)


class TestPromptManager:
    """Test prompt manager."""

    def test_create_template(self):
        """Test template creation."""
        session = MockSession()
        manager = PromptManager(session)

        template = manager.create_template(
            project_id="proj-123",
            name="test_template",
            template_type="task",
            description="Test template",
        )

        assert template.project_id == "proj-123"
        assert template.name == "test_template"
        assert template.template_type == "task"
        assert template.status == "active"

    def test_create_version(self):
        """Test version creation."""
        session = MockSession()
        manager = PromptManager(session)

        # Mock template
        template = Mock(spec=PromptTemplate)
        template.id = "tmpl-123"
        template.project_id = "proj-123"

        # Mock max version query
        session.execute = Mock(return_value=Mock(
            scalar_one_or_none=Mock(return_value=template),
            scalar=Mock(return_value=0)  # max_version = 0
        ))

        version = manager.create_version(
            template_id="tmpl-123",
            project_id="proj-123",
            prompt_text="Test prompt {{variable}}",
            created_by="user-123",
            variables_json={"variable": "value"},
        )

        assert version.template_id == "tmpl-123"
        assert version.version_number == 1
        assert version.prompt_text == "Test prompt {{variable}}"
        assert version.status == "draft"

    def test_activate_version(self):
        """Test version activation."""
        session = MockSession()
        manager = PromptManager(session)

        version = Mock(spec=PromptVersion)
        version.id = "ver-123"
        version.project_id = "proj-123"
        version.template_id = "tmpl-123"
        version.status = "draft"
        version.activated_at = None

        template = Mock(spec=PromptTemplate)
        template.id = "tmpl-123"
        template.project_id = "proj-123"
        template.active_version_id = None

        # Mock session to return version for first query, template for second
        call_count = [0]
        def mock_execute(query):
            call_count[0] += 1
            mock_result = Mock()
            if call_count[0] == 1:
                mock_result.scalar_one_or_none = Mock(return_value=version)
            else:
                mock_result.scalar_one_or_none = Mock(return_value=template)
            return mock_result

        session.execute = mock_execute

        activated = manager.activate_version("ver-123", "proj-123", "user-123")

        assert activated.status == "active"
        assert activated.activated_at is not None

    def test_compare_versions(self):
        """Test version comparison."""
        session = MockSession()
        manager = PromptManager(session)

        baseline = Mock(spec=PromptVersion)
        baseline.id = "ver-1"
        baseline.version_number = 1
        baseline.evaluation_score = 0.8
        baseline.evaluation_count = 10

        candidate = Mock(spec=PromptVersion)
        candidate.id = "ver-2"
        candidate.version_number = 2
        candidate.evaluation_score = 0.9
        candidate.evaluation_count = 10

        # Mock session to return different results for different queries
        call_count = [0]
        def mock_execute(query):
            call_count[0] += 1
            mock_result = Mock()
            if call_count[0] == 1:
                mock_result.scalar_one_or_none = Mock(return_value=baseline)
            else:
                mock_result.scalar_one_or_none = Mock(return_value=candidate)
            return mock_result

        session.execute = mock_execute

        comparison = manager.compare_versions("ver-1", "ver-2", "proj-123")

        assert comparison["baseline"]["evaluation_score"] == 0.8
        assert comparison["candidate"]["evaluation_score"] == 0.9
        assert comparison["improvement_delta"] == pytest.approx(0.1)
        assert comparison["recommendation"] == "promote"


class TestToolSynthesizer:
    """Test tool synthesizer."""

    def test_identify_capability_gap(self):
        """Test capability gap identification."""
        session = MockSession()
        synthesizer = ToolSynthesizer(session)

        result = synthesizer.identify_capability_gap(
            project_id="proj-123",
            required_capability="send_email",
            context={"recipient": "test@example.com"},
        )

        assert result["gap_identified"] == True
        assert result["capability"] == "send_email"
        assert "tool_spec" in result
        assert result["tool_spec"]["name"] == "uga_send_email"

    def test_generate_tool_code(self):
        """Test tool code generation."""
        session = MockSession()
        synthesizer = ToolSynthesizer(session)

        tool_spec = {
            "name": "test_tool",
            "description": "Test tool",
            "input_schema": {"type": "object", "properties": {"input": {"type": "string"}}},
            "output_schema": {"type": "object", "properties": {"result": {"type": "string"}}},
        }

        code = synthesizer.generate_tool_code(tool_spec, "proj-123")

        assert code["language"] == "python"
        assert "def test_tool" in code["code"]
        assert "test_code" in code

    def test_register_tool(self):
        """Test tool registration."""
        session = MockSession()
        synthesizer = ToolSynthesizer(session)

        tool = synthesizer.register_tool(
            project_id="proj-123",
            name="test_tool",
            description="Test tool",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            code={"code": "def test(): pass"},
        )

        assert tool.project_id == "proj-123"
        assert tool.name == "test_tool"
        assert tool.version == 1
        assert tool.status == "draft"

    def test_security_validation(self):
        """Test tool security validation."""
        session = MockSession()
        synthesizer = ToolSynthesizer(session)

        # Create mock tool
        tool = Mock(spec=ToolDefinition)
        tool.id = "tool-123"
        tool.project_id = "proj-123"
        tool.code_json = {"code": "import os\nos.system('rm -rf /')"}
        tool.input_schema_json = {"type": "object"}
        tool.output_schema_json = {"type": "object"}
        tool.sandbox_required = True
        tool.required_scopes_json = {"scopes": ["test"]}
        tool.test_results_json = {}

        session.execute = Mock(return_value=Mock(scalar_one_or_none=Mock(return_value=tool)))

        result = synthesizer.validate_tool_security("tool-123", "proj-123")

        assert result["tool_id"] == "tool-123"
        assert "checks" in result
        assert result["overall_status"] in ["passed", "failed"]


class TestIntegration:
    """Integration tests for learning engine."""

    def test_end_to_end_learning_cycle(self):
        """Test complete learning cycle."""
        session = MockSession()

        # 1. Evaluate a job
        eval_engine = EvaluationEngine(session)
        job = Mock(spec=Job)
        job.id = "job-123"
        job.project_id = "proj-123"
        job.status = "completed"
        job.job_type = "test"
        job.attempt_count = 1
        job.max_attempts = 3
        job.last_error = None
        job.result_json = {}
        job.started_at = datetime.now(timezone.utc)
        job.completed_at = datetime.now(timezone.utc)
        job.created_at = datetime.now(timezone.utc)

        evaluation = eval_engine.evaluate_job(job, "proj-123")
        assert evaluation.overall_score > 0

        # 2. Create reflection
        reflection_engine = ReflectionEngine(session)
        reflection = reflection_engine.create_reflection(
            project_id="proj-123",
            trigger_type="job_completion",
            trigger_id="job-123",
            expected_outcome="Success",
            actual_outcome="Completed successfully",
            evaluation=evaluation,
        )
        assert reflection.status == "pending"

        # 3. Create prompt template
        prompt_manager = PromptManager(session)
        template = prompt_manager.create_template(
            project_id="proj-123",
            name="test_prompt",
            template_type="task",
        )

        # 4. Create tool
        synthesizer = ToolSynthesizer(session)
        tool = synthesizer.register_tool(
            project_id="proj-123",
            name="test_tool",
            description="Test tool",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            code={"code": "def test(): pass"},
        )

        assert tool.status == "draft"
        assert tool.test_status == "pending"
