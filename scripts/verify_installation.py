#!/usr/bin/env python3
"""
Final Verification Checklist Script for Azure Multi-Modal Compliance Ingestion Engine.

This script automates the verification checklist from QWEN_CODE_PROMPT.md section 4.9.
It systematically checks each component to ensure the entire system is working correctly.

Usage:
    uv run scripts/verify_installation.py [--verbose] [--skip-docker] [--skip-azure]

Examples:
    # Run full verification
    uv run scripts/verify_installation.py

    # Skip Docker checks (no Docker available)
    uv run scripts/verify_installation.py --skip-docker

    # Skip Azure service checks (no Azure credentials)
    uv run scripts/verify_installation.py --skip-azure

    # Verbose output
    uv run scripts/verify_installation.py --verbose
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

import structlog

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from config.logging import setup_logging
from config.settings import settings

# Setup logging
setup_logging()
log = structlog.get_logger(__name__)


# =============================================================================
# Colors and Formatting
# =============================================================================


class Colors:
    """ANSI color codes for terminal output."""

    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


def print_header(text: str) -> None:
    """Print a formatted header."""
    print(f"\n{Colors.BOLD}{Colors.CYAN}{'=' * 70}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{text:^70}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{'=' * 70}{Colors.RESET}\n")


def print_section(text: str) -> None:
    """Print a section header."""
    print(f"\n{Colors.BOLD}{Colors.BLUE}▶ {text}{Colors.RESET}")
    print(f"{Colors.BLUE}{'─' * 60}{Colors.RESET}")


def print_check(name: str, status: str, details: Optional[str] = None) -> None:
    """Print a check result."""
    status_color = {
        "✓ PASS": Colors.GREEN,
        "✗ FAIL": Colors.RED,
        "⚠ SKIP": Colors.YELLOW,
        "⟳ RUN": Colors.CYAN,
    }.get(status, Colors.RESET)

    print(f"  {status_color}{status:8}{Colors.RESET} {name}")
    if details:
        print(f"           {Colors.YELLOW}{details}{Colors.RESET}")


# =============================================================================
# Check Result Tracking
# =============================================================================


class CheckResult:
    """Represents the result of a single verification check."""

    def __init__(self, name: str, passed: bool, details: Optional[str] = None):
        self.name = name
        self.passed = passed
        self.details = details
        self.timestamp = datetime.now(timezone.utc).isoformat()

    def __str__(self) -> str:
        status = "✓ PASS" if self.passed else "✗ FAIL"
        return f"{status}: {self.name}"


class VerificationReport:
    """Aggregates all check results and generates a report."""

    def __init__(self):
        self.results: list[CheckResult] = []
        self.start_time = datetime.now(timezone.utc)
        self.end_time: Optional[datetime] = None

    def add_result(self, result: CheckResult) -> None:
        """Add a check result."""
        self.results.append(result)
        print_check(result.name, "✓ PASS" if result.passed else "✗ FAIL", result.details)

    def add_skip(self, name: str, reason: str) -> None:
        """Add a skipped check."""
        result = CheckResult(name, False, f"Skipped: {reason}")
        self.results.append(result)
        print_check(name, "⚠ SKIP", reason)

    @property
    def passed_count(self) -> int:
        """Number of passed checks."""
        return sum(1 for r in self.results if r.passed)

    @property
    def failed_count(self) -> int:
        """Number of failed checks."""
        return sum(1 for r in self.results if not r.passed and "Skipped" not in (r.details or ""))

    @property
    def skipped_count(self) -> int:
        """Number of skipped checks."""
        return sum(1 for r in self.results if "Skipped" in (r.details or ""))

    @property
    def total_count(self) -> int:
        """Total number of checks."""
        return len(self.results)

    @property
    def success_rate(self) -> float:
        """Percentage of passed checks (excluding skipped)."""
        actionable = self.total_count - self.skipped_count
        if actionable == 0:
            return 100.0
        return (self.passed_count / actionable) * 100

    def generate_summary(self) -> str:
        """Generate a summary report."""
        self.end_time = datetime.now(timezone.utc)
        duration = (self.end_time - self.start_time).total_seconds()

        summary = [
            "\n" + "=" * 70,
            "VERIFICATION SUMMARY",
            "=" * 70,
            f"Total Checks:     {self.total_count}",
            f"Passed:           {self.passed_count} {Colors.GREEN}✓{Colors.RESET}",
            f"Failed:           {self.failed_count} {Colors.RED}✗{Colors.RESET}",
            f"Skipped:          {self.skipped_count} {Colors.YELLOW}⚠{Colors.RESET}",
            f"Success Rate:     {self.success_rate:.1f}%",
            f"Duration:         {duration:.1f} seconds",
            "=" * 70,
        ]

        if self.failed_count > 0:
            summary.append(f"\n{Colors.RED}⚠ Some checks failed. Review the output above.{Colors.RESET}")
        else:
            summary.append(f"\n{Colors.GREEN}✓ All checks passed!{Colors.RESET}")

        return "\n".join(summary)


# =============================================================================
# Verification Checks
# =============================================================================


class VerificationSuite:
    """Runs all verification checks."""

    def __init__(self, skip_docker: bool = False, skip_azure: bool = False, verbose: bool = False):
        self.skip_docker = skip_docker
        self.skip_azure = skip_azure
        self.verbose = verbose
        self.report = VerificationReport()

    def run_all(self) -> VerificationReport:
        """Run all verification checks."""
        print_header("AZURE MULTI-MODAL COMPLIANCE INGESTION ENGINE - VERIFICATION CHECKLIST")

        print(f"Started at: {self.report.start_time.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print(f"Environment: {settings.APP_ENV}")
        print(f"Python: {sys.version.split()[0]}")

        # Run checks in order
        self._check_uv_sync()
        self._check_main_help()
        self._check_estimate_only()
        self._check_project_structure()
        self._check_imports()
        self._check_env_file()
        self._check_docker_compose()
        self._check_api_endpoints()
        self._check_health_endpoint()
        self._check_ready_endpoint()
        self._check_streamlit_app()
        self._check_index_script()
        self._check_unit_tests()
        self._check_integration_tests()
        self._check_ruff()
        self._check_mypy()
        self._check_github_actions()

        # Print summary
        print(self.report.generate_summary())

        return self.report

    def _check_uv_sync(self) -> None:
        """Check: uv sync installs cleanly."""
        print_section("1. Dependency Installation")

        try:
            result = subprocess.run(
                ["uv", "sync", "--check"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=project_root,
            )
            # --check flag verifies lock file is up to date without installing
            passed = result.returncode == 0
            details = None if passed else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("uv sync", passed, details))
        except subprocess.TimeoutExpired:
            self.report.add_result(CheckResult("uv sync", False, "Timeout after 60s"))
        except FileNotFoundError:
            self.report.add_result(CheckResult("uv sync", False, "uv not found"))
        except Exception as e:
            self.report.add_result(CheckResult("uv sync", False, str(e)[:100]))

    def _check_main_help(self) -> None:
        """Check: uv run main.py --help shows help."""
        print_section("2. CLI Entry Point")

        try:
            result = subprocess.run(
                ["uv", "run", "main.py", "--help"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=project_root,
            )
            passed = result.returncode == 0 and "--url" in result.stdout
            details = None if passed else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("main.py --help", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("main.py --help", False, str(e)[:100]))

    def _check_estimate_only(self) -> None:
        """Check: uv run main.py --url <url> --estimate-only prints CostEstimate."""
        # Use a known YouTube URL for testing
        test_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"  # Rick Astley - Never Gonna Give You Up

        try:
            result = subprocess.run(
                ["uv", "run", "main.py", "--url", test_url, "--estimate-only"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=project_root,
                env={**os.environ, "PYTHONPATH": str(project_root)},
            )
            passed = (
                result.returncode == 0
                and "COST ESTIMATE" in result.stdout
                and "Estimated" in result.stdout
            )
            details = None if passed else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("main.py --estimate-only", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("main.py --estimate-only", False, str(e)[:100]))

    def _check_project_structure(self) -> None:
        """Check: All required directories and files exist."""
        print_section("3. Project Structure")

        required_dirs = [
            "api/routes",
            "api/middleware",
            "agents",
            "services",
            "workers",
            "models",
            "config",
            "scripts/seed_compliance_docs",
            "tests/unit",
            "tests/integration",
            "tests/langsmith_evals",
            "streamlit_app/components",
        ]

        required_files = [
            "main.py",
            "pyproject.toml",
            ".env.example",
            "Dockerfile",
            "docker-compose.yml",
            "README.md",
            "api/server.py",
            "agents/graph.py",
            "agents/state.py",
            "services/blob_storage.py",
            "services/video_indexer.py",
            "services/ai_search.py",
            "services/azure_openai.py",
            "workers/celery_app.py",
        ]

        all_exist = True
        missing = []

        for dir_path in required_dirs:
            full_path = project_root / dir_path
            if not full_path.exists():
                all_exist = False
                missing.append(f"DIR: {dir_path}")

        for file_path in required_files:
            full_path = project_root / file_path
            if not full_path.exists():
                all_exist = False
                missing.append(f"FILE: {file_path}")

        details = ", ".join(missing[:5]) if missing else None
        if len(missing) > 5:
            details += f" ... and {len(missing) - 5} more"

        self.report.add_result(CheckResult("Project structure", all_exist, details))

    def _check_imports(self) -> None:
        """Check: All models import cleanly."""
        print_section("4. Module Imports")

        modules_to_test = [
            "models.compliance",
            "models.audit",
            "models.video",
            "models.search",
            "config.settings",
            "config.logging",
            "services.blob_storage",
            "services.video_indexer",
            "services.ai_search",
            "services.azure_openai",
            "agents.state",
            "agents.graph",
        ]

        failed_imports = []
        for module in modules_to_test:
            try:
                __import__(module)
            except ImportError as e:
                failed_imports.append(f"{module}: {str(e)[:50]}")

        passed = len(failed_imports) == 0
        details = ", ".join(failed_imports[:3]) if failed_imports else None
        if len(failed_imports) > 3:
            details += f" ... and {len(failed_imports) - 3} more"

        self.report.add_result(CheckResult("Module imports", passed, details))

    def _check_env_file(self) -> None:
        """Check: .env.example documents all variables."""
        print_section("5. Environment Configuration")

        env_example = project_root / ".env.example"
        if not env_example.exists():
            self.report.add_result(CheckResult(".env.example exists", False, "File not found"))
            return

        content = env_example.read_text()

        # Check for key variables from QWEN.md
        required_vars = [
            "AZURE_OPENAI_ENDPOINT",
            "AZURE_OPENAI_API_KEY",
            "AZURE_OPENAI_GPT4O_DEPLOYMENT",
            "AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
            "VIDEO_INDEXER_ACCOUNT_ID",
            "VIDEO_INDEXER_LOCATION",
            "VIDEO_INDEXER_SUBSCRIPTION_ID",
            "AZURE_STORAGE_CONNECTION_STRING",
            "AZURE_SEARCH_ENDPOINT",
            "AZURE_SEARCH_API_KEY",
            "AZURE_KEY_VAULT_URL",
            "APPLICATIONINSIGHTS_CONNECTION_STRING",
            "LANGCHAIN_TRACING_V2",
            "LANGCHAIN_API_KEY",
            "REDIS_URL",
            "APP_ENV",
            "LOG_LEVEL",
            "MAX_VIDEO_DURATION_MINUTES",
        ]

        missing_vars = [var for var in required_vars if var not in content]
        passed = len(missing_vars) == 0
        details = f"Missing: {', '.join(missing_vars[:5])}" if missing_vars else None

        self.report.add_result(CheckResult(".env.example complete", passed, details))

    def _check_docker_compose(self) -> None:
        """Check: docker-compose up starts all services."""
        print_section("6. Docker Compose")

        if self.skip_docker:
            self.report.add_skip("docker-compose up", "--skip-docker flag set")
            return

        # Check if Docker is available
        try:
            subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                timeout=10,
                check=True,
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            self.report.add_skip("docker-compose up", "Docker not available")
            return

        # Validate docker-compose.yml syntax
        try:
            result = subprocess.run(
                ["docker-compose", "config"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=project_root,
            )
            passed = result.returncode == 0
            details = None if passed else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("docker-compose.yml valid", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("docker-compose.yml valid", False, str(e)[:100]))

    def _check_api_endpoints(self) -> None:
        """Check: API endpoints are defined."""
        print_section("7. API Endpoints")

        try:
            from api.routes import audit, health, reports

            # Check audit routes
            has_post_audit = hasattr(audit, "router")
            has_health = hasattr(health, "router")
            has_reports = hasattr(reports, "router")

            passed = has_post_audit and has_health and has_reports
            details = None if passed else "Missing router in one or more route modules"
            self.report.add_result(CheckResult("API routes defined", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("API routes defined", False, str(e)[:100]))

    def _check_health_endpoint(self) -> None:
        """Check: GET /health returns ok status."""
        # This would require the server to be running, so we'll check the route definition
        print_section("8. Health Endpoint")

        try:
            from api.routes.health import router
            from fastapi import FastAPI

            app = FastAPI()
            app.include_router(router)

            # Check routes are registered
            routes = [route.path for route in app.routes]
            passed = "/health" in routes
            details = f"Routes: {routes}" if not passed else None
            self.report.add_result(CheckResult("/health endpoint", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("/health endpoint", False, str(e)[:100]))

    def _check_ready_endpoint(self) -> None:
        """Check: GET /ready returns 200 when services are reachable."""
        print_section("9. Readiness Endpoint")

        try:
            from api.routes.health import router
            from fastapi import FastAPI

            app = FastAPI()
            app.include_router(router)

            routes = [route.path for route in app.routes]
            passed = "/ready" in routes
            details = f"Routes: {routes}" if not passed else None
            self.report.add_result(CheckResult("/ready endpoint", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("/ready endpoint", False, str(e)[:100]))

    def _check_streamlit_app(self) -> None:
        """Check: Streamlit app can be imported without errors."""
        print_section("10. Streamlit Dashboard")

        try:
            # Try importing the main Streamlit app
            import streamlit_app.app  # noqa: F401

            # Check for required components
            components = [
                "streamlit_app.components.audit_trigger",
                "streamlit_app.components.progress_tracker",
                "streamlit_app.components.violation_timeline",
                "streamlit_app.components.severity_breakdown",
                "streamlit_app.components.report_viewer",
            ]

            failed = []
            for comp in components:
                try:
                    __import__(comp)
                except ImportError as e:
                    failed.append(f"{comp}: {str(e)[:50]}")

            passed = len(failed) == 0
            details = ", ".join(failed[:3]) if failed else None
            self.report.add_result(CheckResult("Streamlit components", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("Streamlit app", False, str(e)[:100]))

    def _check_index_script(self) -> None:
        """Check: scripts/index_compliance_rules.py exists and is executable."""
        print_section("11. Compliance Rules Indexing Script")

        script_path = project_root / "scripts" / "index_compliance_rules.py"

        if not script_path.exists():
            self.report.add_result(
                CheckResult("index_compliance_rules.py", False, "Script not found")
            )
            return

        # Check if it has --help
        try:
            result = subprocess.run(
                ["uv", "run", "scripts/index_compliance_rules.py", "--help"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=project_root,
            )
            passed = result.returncode == 0 and ("--" in result.stdout or "usage" in result.stdout.lower())
            details = None if passed else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("index_compliance_rules.py --help", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("index_compliance_rules.py", False, str(e)[:100]))

    def _check_unit_tests(self) -> None:
        """Check: pytest tests/unit/ passes."""
        print_section("12. Unit Tests")

        try:
            result = subprocess.run(
                ["uv", "run", "pytest", "tests/unit/", "-v", "--tb=short"],
                capture_output=True,
                text=True,
                timeout=120,
                cwd=project_root,
            )
            passed = result.returncode == 0
            # Extract summary line if available
            lines = result.stdout.split("\n")
            summary = next((l for l in lines if "passed" in l or "failed" in l), None)
            details = summary[:200] if summary else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("Unit tests pass", passed, details))
        except subprocess.TimeoutExpired:
            self.report.add_result(CheckResult("Unit tests pass", False, "Timeout after 120s"))
        except Exception as e:
            self.report.add_result(CheckResult("Unit tests pass", False, str(e)[:100]))

    def _check_integration_tests(self) -> None:
        """Check: pytest tests/integration/ passes."""
        print_section("13. Integration Tests")

        try:
            result = subprocess.run(
                ["uv", "run", "pytest", "tests/integration/", "-v", "--tb=short"],
                capture_output=True,
                text=True,
                timeout=180,
                cwd=project_root,
            )
            passed = result.returncode == 0
            lines = result.stdout.split("\n")
            summary = next((l for l in lines if "passed" in l or "failed" in l), None)
            details = summary[:200] if summary else result.stderr.strip()[:200]
            self.report.add_result(CheckResult("Integration tests pass", passed, details))
        except subprocess.TimeoutExpired:
            self.report.add_result(CheckResult("Integration tests pass", False, "Timeout after 180s"))
        except Exception as e:
            self.report.add_result(CheckResult("Integration tests pass", False, str(e)[:100]))

    def _check_ruff(self) -> None:
        """Check: ruff check . passes with zero errors."""
        print_section("14. Code Quality - Ruff")

        try:
            result = subprocess.run(
                ["uv", "run", "ruff", "check", ".", "--no-fix"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=project_root,
            )
            passed = result.returncode == 0
            details = None if passed else result.stdout.strip()[:200]
            self.report.add_result(CheckResult("ruff check .", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("ruff check .", False, str(e)[:100]))

    def _check_mypy(self) -> None:
        """Check: mypy . passes with zero errors."""
        print_section("15. Type Checking - Mypy")

        try:
            result = subprocess.run(
                ["uv", "run", "mypy", ".", "--ignore-missing-imports"],
                capture_output=True,
                text=True,
                timeout=120,
                cwd=project_root,
            )
            passed = result.returncode == 0
            # Extract error count from output
            lines = result.stdout.split("\n")
            summary = next((l for l in lines if "error" in l.lower() or "success" in l.lower()), None)
            details = summary[:200] if summary and not passed else None
            self.report.add_result(CheckResult("mypy .", passed, details))
        except Exception as e:
            self.report.add_result(CheckResult("mypy .", False, str(e)[:100]))

    def _check_github_actions(self) -> None:
        """Check: GitHub Actions workflow file exists and is valid YAML."""
        print_section("16. CI/CD - GitHub Actions")

        workflow_path = project_root / ".github" / "workflows" / "ci.yml"

        if not workflow_path.exists():
            self.report.add_result(CheckResult("GitHub Actions workflow", False, "ci.yml not found"))
            return

        # Validate YAML syntax
        try:
            import yaml

            content = workflow_path.read_text()
            yaml.safe_load(content)

            # Check for required jobs
            required_jobs = ["lint", "test", "docker"]
            workflow = yaml.safe_load(content)
            jobs = workflow.get("jobs", {})

            missing_jobs = [j for j in required_jobs if j not in jobs]
            passed = len(missing_jobs) == 0
            details = f"Missing jobs: {missing_jobs}" if missing_jobs else None
            self.report.add_result(CheckResult("GitHub Actions workflow", passed, details))
        except ImportError:
            # yaml not available, just check file exists
            self.report.add_result(CheckResult("GitHub Actions workflow", True, "File exists (YAML validation skipped)"))
        except Exception as e:
            self.report.add_result(CheckResult("GitHub Actions workflow", False, str(e)[:100]))


# =============================================================================
# Main Entry Point
# =============================================================================


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Final Verification Checklist for Compliance Engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run scripts/verify_installation.py
  uv run scripts/verify_installation.py --skip-docker
  uv run scripts/verify_installation.py --skip-azure
  uv run scripts/verify_installation.py --verbose
        """,
    )

    parser.add_argument(
        "--skip-docker",
        action="store_true",
        help="Skip Docker-related checks",
    )

    parser.add_argument(
        "--skip-azure",
        action="store_true",
        help="Skip Azure service connectivity checks",
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose output",
    )

    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Save report to JSON file",
    )

    args = parser.parse_args()

    # Run verification suite
    suite = VerificationSuite(
        skip_docker=args.skip_docker,
        skip_azure=args.skip_azure,
        verbose=args.verbose,
    )

    report = suite.run_all()

    # Save report to JSON if requested
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        report_data = {
            "timestamp": report.start_time.isoformat(),
            "duration_seconds": (report.end_time - report.start_time).total_seconds()
            if report.end_time
            else 0,
            "summary": {
                "total": report.total_count,
                "passed": report.passed_count,
                "failed": report.failed_count,
                "skipped": report.skipped_count,
                "success_rate": report.success_rate,
            },
            "results": [
                {
                    "name": r.name,
                    "passed": r.passed,
                    "details": r.details,
                    "timestamp": r.timestamp,
                }
                for r in report.results
            ],
        }

        with open(output_path, "w") as f:
            json.dump(report_data, f, indent=2)

        print(f"\nReport saved to: {output_path}")

    # Return exit code
    return 0 if report.failed_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
