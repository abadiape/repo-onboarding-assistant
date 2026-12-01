from dataclasses import asdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.onboarding_experience import generate_onboarding_experience
from analyzers.onboarding_prioritization import build_candidate_inventory, generate_onboarding_narrative
from models.models import RepositoryFile, RepositoryModel


def test_experience_uses_existing_files_and_explains_the_learning_order():
    workflows = [{
        "name": "Repository Understanding Workflow", "description": "Collects repository knowledge.",
        "capabilities": ["Repository Analysis"], "source_modules": ["src/scan.py"],
    }]
    capabilities = [
        {"name": "Repository Analysis", "description": "Discovers the repository.",
         "source_modules": ["src/scan.py", "tests/test_scan.py", "../outside.py"]},
        {"name": "Architectural Analysis", "description": "Explains structure.",
         "source_modules": ["src/architecture.py"]},
    ]
    findings = [{"title": "Main workflow", "description": "Connects the main activities."}]
    entry_points = [{"file": "src/main.py", "symbol": "main"}]
    paths = ["README.md", "src/main.py", "src/scan.py", "src/architecture.py",
             "tests/test_scan.py", "outputs/generated.json", "src/dashboard.py"]
    model = RepositoryModel(
        repository_name="example", readme_summary="An example that helps readers.",
        files=[RepositoryFile(path, "source") for path in paths],
        directories=["src", "tests", "outputs"],
    )

    def generate(reverse=False):
        inventory = build_candidate_inventory(
            list(reversed(findings)) if reverse else findings,
            list(reversed(workflows)) if reverse else workflows,
            list(reversed(capabilities)) if reverse else capabilities,
            [], entry_points, [], [],
        )
        narrative = generate_onboarding_narrative("example", "An example.", inventory)
        return generate_onboarding_experience(model, "An example.", narrative, workflows, capabilities, findings)

    experience = generate()
    assert asdict(experience) == asdict(generate(True))
    assert experience.repository_overview.primary_workflow == workflows[0]["name"]
    assert experience.repository_overview.purpose == model.readme_summary
    assert [concept.name for concept in experience.core_concepts] == [
        "Repository Analysis", "Architectural Analysis",
    ]
    files = [item.path for item in experience.recommended_files]
    assert files == ["README.md", "src/main.py", "src/scan.py", "src/architecture.py"]
    assert all(item.reason and item.priority for item in experience.recommended_files)
    assert [step.recommended_files for step in experience.learning_path] == [
        ["README.md"], ["src/main.py"], ["src/scan.py"], ["src/architecture.py"],
    ]
    assert all(step.objective and step.expected_outcome for step in experience.learning_path)
    assert {item.path for item in experience.ignore_for_now} == {"outputs", "src/dashboard.py", "tests"}
    assert all(item.explanation for item in experience.start_here.recommendations)
    assert "score" not in str(asdict(experience)).lower()
    assert "confidence" not in str(asdict(experience)).lower()


def test_empty_repository_does_not_invent_files_or_concepts():
    narrative = generate_onboarding_narrative("empty", "", [])
    experience = generate_onboarding_experience(RepositoryModel("empty"), "", narrative, [], [], [])
    assert not experience.recommended_files
    assert not experience.learning_path
    assert not experience.core_concepts
    assert experience.repository_overview.primary_workflow == "Not identified"
