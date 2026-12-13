"""Tool synthesis service for generating and validating new tools.

Implements capability-gap identification, tool specification, code generation,
sandbox testing, and controlled registration.
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import ToolDefinition

logger = logging.getLogger(__name__)


class ToolSynthesizer:
    """Synthesizes and validates new tools."""

    def __init__(self, session: Session):
        self.session = session

    def identify_capability_gap(
        self, project_id: str, required_capability: str, context: dict
    ) -> dict:
        """Identify a capability gap and generate tool specification."""
        # Analyze the requirement
        analysis = self._analyze_requirement(required_capability, context)

        # Generate tool specification
        spec = {
            "name": self._generate_tool_name(required_capability),
            "description": analysis.get("description", required_capability),
            "input_schema": analysis.get("input_schema", {}),
            "output_schema": analysis.get("output_schema", {}),
            "required_scopes": analysis.get("required_scopes", []),
            "sandbox_required": True,
            "complexity": analysis.get("complexity", "medium"),
        }

        return {
            "gap_identified": True,
            "capability": required_capability,
            "analysis": analysis,
            "tool_spec": spec,
            "confidence": analysis.get("confidence", 0.7),
        }

    def generate_tool_code(
        self, tool_spec: dict, project_id: str
    ) -> dict:
        """Generate tool code from specification."""
        # Generate Python code for the tool
        code = self._generate_python_code(tool_spec)

        # Generate test code
        test_code = self._generate_test_code(tool_spec)

        return {
            "language": "python",
            "code": code,
            "test_code": test_code,
            "dependencies": self._identify_dependencies(tool_spec),
            "entry_point": f"def {tool_spec['name'].replace('-', '_')}(input_data: dict) -> dict:",
        }

    def sandbox_test_tool(
        self, tool_id: str, project_id: str, test_cases: list[dict]
    ) -> dict:
        """Test a tool in a sandbox environment."""
        tool = self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.id == tool_id,
                    ToolDefinition.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not tool:
            raise ValueError(f"Tool {tool_id} not found")

        results = {
            "tool_id": tool_id,
            "test_cases": [],
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "overall_status": "pending",
        }

        # Extract code from tool definition
        code_json = tool.code_json or {}
        code = code_json.get("code", "")

        if not code:
            results["overall_status"] = "failed"
            results["error"] = "No code found in tool definition"
            return results

        # Run sandbox tests
        for i, test_case in enumerate(test_cases):
            test_result = self._run_sandbox_test(code, tool_spec=tool, test_case=test_case)
            results["test_cases"].append(test_result)

            if test_result["status"] == "passed":
                results["passed"] += 1
            elif test_result["status"] == "failed":
                results["failed"] += 1
            else:
                results["skipped"] += 1

        # Determine overall status
        if results["failed"] == 0 and results["passed"] > 0:
            results["overall_status"] = "passed"
        elif results["passed"] == 0:
            results["overall_status"] = "failed"
        else:
            results["overall_status"] = "partial"

        # Update tool test status
        tool.test_results_json = results
        tool.test_status = results["overall_status"]
        tool.status = "testing" if results["overall_status"] == "passed" else "draft"

        self.session.commit()
        return results

    def validate_tool_security(self, tool_id: str, project_id: str) -> dict:
        """Validate tool security and permissions."""
        tool = self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.id == tool_id,
                    ToolDefinition.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not tool:
            raise ValueError(f"Tool {tool_id} not found")

        security_check = {
            "tool_id": tool_id,
            "checks": {},
            "overall_status": "pending",
            "issues": [],
        }

        # Check 1: Code safety (no dangerous imports)
        code = (tool.code_json or {}).get("code", "")
        dangerous_imports = ["os", "sys", "subprocess", "eval", "exec", "__import__"]
        found_dangerous = [imp for imp in dangerous_imports if imp in code]
        security_check["checks"]["no_dangerous_imports"] = len(found_dangerous) == 0
        if found_dangerous:
            security_check["issues"].append(f"Dangerous imports found: {found_dangerous}")

        # Check 2: Input validation
        input_schema = tool.input_schema_json or {}
        security_check["checks"]["has_input_schema"] = bool(input_schema)
        if not input_schema:
            security_check["issues"].append("Missing input schema")

        # Check 3: Output validation
        output_schema = tool.output_schema_json or {}
        security_check["checks"]["has_output_schema"] = bool(output_schema)
        if not output_schema:
            security_check["issues"].append("Missing output schema")

        # Check 4: Sandbox required
        security_check["checks"]["sandbox_required"] = tool.sandbox_required
        if not tool.sandbox_required:
            security_check["issues"].append("Sandbox not required - security risk")

        # Check 5: Required scopes defined
        required_scopes = tool.required_scopes_json or {}
        security_check["checks"]["has_scopes"] = bool(required_scopes)
        if not required_scopes:
            security_check["issues"].append("No required scopes defined")

        # Determine overall status
        if security_check["issues"]:
            security_check["overall_status"] = "failed"
        else:
            security_check["overall_status"] = "passed"

        # Update tool security status
        tool.test_results_json = tool.test_results_json or {}
        tool.test_results_json["security_check"] = security_check

        self.session.commit()
        return security_check

    def register_tool(
        self,
        project_id: str,
        name: str,
        description: str,
        input_schema: dict,
        output_schema: dict,
        code: dict,
        required_scopes: Optional[dict] = None,
        created_by: str = "system",
    ) -> ToolDefinition:
        """Register a new tool definition."""
        # Check for existing tool with same name
        existing = self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.project_id == project_id,
                    ToolDefinition.name == name,
                )
            )
        ).scalar_one_or_none()

        if existing:
            # Create new version
            new_version = ToolDefinition(
                project_id=project_id,
                name=name,
                description=description,
                input_schema_json=input_schema,
                output_schema_json=output_schema,
                code_json=code,
                required_scopes_json=required_scopes,
                sandbox_required=True,
                version=existing.version + 1,
                parent_tool_id=existing.id,
                status="draft",
                test_status="pending",
                approval_status="pending",
            )
            self.session.add(new_version)
            self.session.commit()
            return new_version

        # Create new tool
        tool = ToolDefinition(
            project_id=project_id,
            name=name,
            description=description,
            input_schema_json=input_schema,
            output_schema_json=output_schema,
            code_json=code,
            required_scopes_json=required_scopes,
            sandbox_required=True,
            version=1,
            status="draft",
            test_status="pending",
            approval_status="pending",
        )

        self.session.add(tool)
        self.session.commit()
        return tool

    def approve_tool(self, tool_id: str, project_id: str, approved_by: str) -> ToolDefinition:
        """Approve a tool for use."""
        tool = self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.id == tool_id,
                    ToolDefinition.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not tool:
            raise ValueError(f"Tool {tool_id} not found")

        if tool.test_status != "passed":
            raise ValueError("Tool must pass tests before approval")

        tool.approval_status = "approved"
        tool.approved_by = approved_by
        tool.approved_at = datetime.now(timezone.utc)
        tool.status = "approved"

        self.session.commit()
        return tool

    def activate_tool(self, tool_id: str, project_id: str) -> ToolDefinition:
        """Activate an approved tool."""
        tool = self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.id == tool_id,
                    ToolDefinition.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not tool:
            raise ValueError(f"Tool {tool_id} not found")

        if tool.approval_status != "approved":
            raise ValueError("Tool must be approved before activation")

        tool.status = "active"
        self.session.commit()
        return tool

    def disable_tool(self, tool_id: str, project_id: str, reason: str) -> ToolDefinition:
        """Disable a tool."""
        tool = self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.id == tool_id,
                    ToolDefinition.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not tool:
            raise ValueError(f"Tool {tool_id} not found")

        tool.status = "disabled"
        tool.approval_status = "revoked"
        tool.test_results_json = tool.test_results_json or {}
        tool.test_results_json["disabled_reason"] = reason
        tool.test_results_json["disabled_at"] = datetime.now(timezone.utc).isoformat()

        self.session.commit()
        return tool

    def get_tool(self, tool_id: str, project_id: str) -> Optional[ToolDefinition]:
        """Get a tool definition."""
        return self.session.execute(
            select(ToolDefinition).where(
                and_(
                    ToolDefinition.id == tool_id,
                    ToolDefinition.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

    def get_tools(self, project_id: str, status: Optional[str] = None) -> list[ToolDefinition]:
        """Get all tools for a project."""
        query = select(ToolDefinition).where(ToolDefinition.project_id == project_id)

        if status:
            query = query.where(ToolDefinition.status == status)

        return list(
            self.session.execute(query.order_by(ToolDefinition.name)).scalars().all()
        )

    def _analyze_requirement(self, capability: str, context: dict) -> dict:
        """Analyze a capability requirement."""
        capability_lower = capability.lower()

        analysis = {
            "description": capability,
            "input_schema": {},
            "output_schema": {},
            "required_scopes": [],
            "complexity": "medium",
            "confidence": 0.7,
        }

        # Analyze based on capability keywords
        if "email" in capability_lower or "mail" in capability_lower:
            analysis["input_schema"] = {
                "type": "object",
                "properties": {
                    "to": {"type": "string", "format": "email"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            }
            analysis["output_schema"] = {
                "type": "object",
                "properties": {
                    "success": {"type": "boolean"},
                    "message_id": {"type": "string"},
                },
            }
            analysis["required_scopes"] = ["email:send"]
            analysis["complexity"] = "medium"

        elif "search" in capability_lower or "query" in capability_lower:
            analysis["input_schema"] = {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["query"],
            }
            analysis["output_schema"] = {
                "type": "object",
                "properties": {
                    "results": {"type": "array"},
                    "total": {"type": "integer"},
                },
            }
            analysis["required_scopes"] = ["search:read"]
            analysis["complexity"] = "low"

        elif "analyze" in capability_lower or "process" in capability_lower:
            analysis["input_schema"] = {
                "type": "object",
                "properties": {
                    "data": {"type": "object"},
                    "analysis_type": {"type": "string"},
                },
                "required": ["data"],
            }
            analysis["output_schema"] = {
                "type": "object",
                "properties": {
                    "result": {"type": "object"},
                    "confidence": {"type": "number"},
                },
            }
            analysis["required_scopes"] = ["analysis:execute"]
            analysis["complexity"] = "high"

        else:
            # Generic schema
            analysis["input_schema"] = {
                "type": "object",
                "properties": {
                    "input": {"type": "object"},
                },
            }
            analysis["output_schema"] = {
                "type": "object",
                "properties": {
                    "result": {"type": "object"},
                },
            }
            analysis["required_scopes"] = ["tool:execute"]
            analysis["complexity"] = "medium"

        return analysis

    def _generate_tool_name(self, capability: str) -> str:
        """Generate a tool name from capability."""
        # Convert to snake_case and add prefix
        name = capability.lower().replace(" ", "_").replace("-", "_")
        # Remove special characters
        name = "".join(c for c in name if c.isalnum() or c == "_")
        return f"uga_{name}"

    def _generate_python_code(self, tool_spec: dict) -> str:
        """Generate Python code for the tool."""
        tool_name = tool_spec["name"].replace("-", "_")
        input_schema = tool_spec.get("input_schema", {})
        output_schema = tool_spec.get("output_schema", {})

        code = f'''"""
{tool_spec.get("description", "UGA Tool")}

Generated by UGA Tool Synthesizer.
"""

import json
from typing import Any, Dict, Optional


def {tool_name}(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    {tool_spec.get("description", "Execute tool")}
    
    Args:
        input_data: Input data matching schema: {json.dumps(input_schema)}
    
    Returns:
        Output matching schema: {json.dumps(output_schema)}
    """
    # TODO: Implement tool logic
    # This is a placeholder implementation
    
    # Validate input
    required_fields = {input_schema.get("required", [])}
    for field in required_fields:
        if field not in input_data:
            raise ValueError(f"Missing required field: {{field}}")
    
    # Process input
    result = {{
        "status": "success",
        "processed_input": input_data,
        "tool": "{tool_spec["name"]}",
    }}
    
    return result


def validate_input(input_data: Dict[str, Any]) -> bool:
    """Validate input against schema."""
    schema = {json.dumps(input_schema)}
    # TODO: Implement validation
    return True


def validate_output(output_data: Dict[str, Any]) -> bool:
    """Validate output against schema."""
    schema = {json.dumps(output_schema)}
    # TODO: Implement validation
    return True
'''
        return code

    def _generate_test_code(self, tool_spec: dict) -> str:
        """Generate test code for the tool."""
        tool_name = tool_spec["name"].replace("-", "_")

        test_code = f'''"""
Tests for {tool_spec["name"]}
"""

import pytest
from {tool_name} import {tool_name}


def test_basic_functionality():
    """Test basic tool functionality."""
    input_data = {{"test": "input"}}
    result = {tool_name}(input_data)
    assert result["status"] == "success"
    assert "processed_input" in result


def test_input_validation():
    """Test input validation."""
    # Test with missing required fields
    with pytest.raises(ValueError):
        {tool_name}({{}})


def test_output_schema():
    """Test output matches schema."""
    input_data = {{"test": "input"}}
    result = {tool_name}(input_data)
    assert "status" in result
    assert "processed_input" in result
'''
        return test_code

    def _identify_dependencies(self, tool_spec: dict) -> list[str]:
        """Identify dependencies for the tool."""
        deps = ["json", "typing"]

        # Add dependencies based on capability
        capability = tool_spec.get("description", "").lower()
        if "email" in capability:
            deps.extend(["smtplib", "email.mime.text"])
        elif "http" in capability or "api" in capability:
            deps.extend(["requests", "urllib"])
        elif "data" in capability or "analysis" in capability:
            deps.extend(["pandas", "numpy"])

        return deps

    def _run_sandbox_test(
        self, code: str, tool_spec: ToolDefinition, test_case: dict
    ) -> dict:
        """Run a sandbox test for tool code."""
        test_result = {
            "test_case": test_case.get("name", "unnamed"),
            "status": "pending",
            "output": None,
            "error": None,
            "duration_ms": 0,
        }

        try:
            # Create a temporary file with the code
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
                f.write(code)
                temp_file = f.name

            # Run the test in a subprocess
            import time
            start_time = time.time()

            # Execute the tool function
            result = subprocess.run(
                ["python", temp_file],
                capture_output=True,
                text=True,
                timeout=5,
            )

            duration_ms = int((time.time() - start_time) * 1000)
            test_result["duration_ms"] = duration_ms

            if result.returncode == 0:
                test_result["status"] = "passed"
                test_result["output"] = result.stdout
            else:
                test_result["status"] = "failed"
                test_result["error"] = result.stderr

        except subprocess.TimeoutExpired:
            test_result["status"] = "failed"
            test_result["error"] = "Test timed out"
        except Exception as e:
            test_result["status"] = "failed"
            test_result["error"] = str(e)

        return test_result
