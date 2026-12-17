"""무결성 검증 테스트 (강의 제출물 2: 무결성이 입증된 전체 소스코드).

docs/security_checklist_final.md의 '무결성 검증' 표 I-1 ~ I-9 중 코드로 확인할 수 있는 항목을 검사한다.

- 저장소 루트는 alt/의 상위 폴더다. 이 파일은 alt/ 에서 `python -m pytest`로 돈다.
- git 이력 검사(I-4)는 .git이 없거나 얕은 clone(--depth)이면 건너뛴다 (판단할 이력이 없음).
- 아직 문서가 없어 충족하지 못한 항목은 xfail(strict=True)로 표시한다. 문서를 채우면 XPASS가 되어
  실패로 보이므로, 그때 xfail 표시를 지우고 체크리스트의 ☐를 ☑로 바꾼다 (보안 테스트와 같은 방식).
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

ALT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ALT_DIR.parent
DOCS_DIR = REPO_ROOT / "docs"

# I-1: 앱을 이루는 파일 (진입점, 연결, 모듈, 프롬프트, 설정)
REQUIRED_SOURCES = (
    "app.py",
    "backend.py",
    "convert_fnguide.py",
    "hynix_nowcast/__init__.py",
    "hynix_nowcast/data_loader.py",
    "hynix_nowcast/preprocess.py",
    "hynix_nowcast/forecaster.py",
    "hynix_nowcast/llm_module.py",
    "prompts/brief_generation.txt",
    "prompts/guidance_extraction.txt",
    "requirements.txt",
    ".env.example",
)
# I-2: import 이름 → requirements.txt의 배포 이름 (이름이 다른 것만)
IMPORT_TO_DIST = {"dotenv": "python-dotenv"}
LOCAL_MODULES = {"backend", "hynix_nowcast", "backtest_ratio_rule", "convert_fnguide", "app", "test_pii_payload"}
# I-3: 최상위 README에 있어야 하는 내용 (제목 또는 본문에 이 낱말이 있어야 함)
README_REQUIRED = {
    "앱 소개": ("소개",),
    "실행 방법": ("실행",),
    "팀원 역할": ("역할",),
    "배포 URL": ("streamlit.app",),
}
# I-7: 5장 E2E 시나리오 전 건
E2E_IDS = tuple(f"E2E-{n:02d}" for n in range(1, 13))
E2E_RESULTS = DOCS_DIR / "integration_test_results.md"
# I-8: 교차 테스트로 접수된 이슈 (2026-12-17 GitHub 이슈 목록 기준, 33·34는 35와 같은 제안)
CROSS_TEST_ISSUES = (30, 31, 32, 33, 34, 35, 36)
CROSS_TEST_DOC = DOCS_DIR / "cross_test_issues.md"


def _python_files() -> list[Path]:
    return sorted(path for path in ALT_DIR.rglob("*.py") if ".venv" not in path.parts and "tests" not in path.parts)


def _md_table_rows(text: str) -> list[list[str]]:
    """마크다운 표의 본문 행을 칸 목록으로 돌려준다 (머리글과 구분선 제외)."""
    rows = []
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    for index, line in enumerate(lines):
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        if index + 1 < len(lines) and re.fullmatch(r"\|?\s*:?-{3,}.*", lines[index + 1]):
            continue  # 머리글 행
        rows.append(cells)
    return rows


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def _has_full_history() -> bool:
    try:
        return (REPO_ROOT / ".git").exists() and _git("rev-parse", "--is-shallow-repository").strip() == "false"
    except (OSError, subprocess.CalledProcessError):
        return False


# =============================================================================
# I-1 전체 소스코드
# =============================================================================
def test_int1_source_files_present_and_compile():
    """앱 소스, 모듈, 프롬프트, 설정 형식 파일이 모두 있고, 파이썬 파일은 문법 오류 없이 컴파일된다."""
    missing = [name for name in REQUIRED_SOURCES if not (ALT_DIR / name).is_file()]
    assert missing == [], f"저장소에 없는 파일: {missing}"
    broken = {}
    for path in _python_files():
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as exc:
            broken[str(path.relative_to(ALT_DIR))] = f"{exc.lineno}행: {exc.msg}"
    assert broken == {}


# =============================================================================
# I-2 requirements.txt
# =============================================================================
def _requirements() -> dict[str, str]:
    pins = {}
    for raw in (ALT_DIR / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            name, sep, version = line.partition("==")
            pins[name.strip().lower()] = version.strip() if sep else ""
    return pins


def _optional_import_nodes(tree: ast.AST) -> set[int]:
    """`try: import x / except ImportError:`로 감싼 선택 import (없어도 앱이 돈다)의 노드 id."""
    optional = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and any(
            isinstance(handler.type, ast.Name) and handler.type.id in ("ImportError", "ModuleNotFoundError")
            for handler in node.handlers
        ):
            optional.update(id(child) for stmt in node.body for child in ast.walk(stmt))
    return optional


def _third_party_imports() -> set[str]:
    names = set()
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        optional = _optional_import_nodes(tree)
        for node in ast.walk(tree):
            if id(node) in optional:
                continue
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
    return {name for name in names if name not in sys.stdlib_module_names and name not in LOCAL_MODULES}


def test_int2_requirements_pinned_and_cover_imports():
    """앱 코드가 import하는 외부 패키지가 모두 requirements.txt에 있고, 모든 줄이 ==로 버전 고정이다.

    ImportError를 잡는 try 안의 선택 import(예: data_loader의 lxml)는 없어도 앱이 돌아서 뺀다.
    """
    pins = _requirements()
    assert {name: version for name, version in pins.items() if not version} == {}, "== 버전 고정이 없는 줄"
    needed = {IMPORT_TO_DIST.get(name, name).lower() for name in _third_party_imports()}
    assert sorted(needed - set(pins)) == [], "requirements.txt에 없는 패키지"


# =============================================================================
# I-3 README
# =============================================================================
@pytest.mark.xfail(strict=True, reason="I-3: 저장소 최상위 README.md가 아직 없다 (alt/README.md는 앱 설명만 있음)")
def test_int3_root_readme_has_required_sections():
    """저장소 첫 화면(최상위 README.md)에 앱 소개, 실행 방법, 팀원 역할, 배포 URL이 있다."""
    readme = REPO_ROOT / "README.md"
    assert readme.is_file(), "최상위 README.md 없음"
    text = readme.read_text(encoding="utf-8")
    missing = [part for part, words in README_REQUIRED.items() if not any(word in text for word in words)]
    assert missing == []


# =============================================================================
# I-4 Git 히스토리와 PR 이력
# =============================================================================
@pytest.mark.skipif(not _has_full_history(), reason="I-4: .git이 없거나 얕은 clone이라 이력을 판단할 수 없음")
def test_int4_git_history_and_pr_merges_are_preserved():
    """커밋 이력이 squash로 합쳐지지 않았다: 커밋이 충분히 많고, PR 병합 커밋과 여러 작성자가 남아 있다."""
    commits = _git("rev-list", "--count", "HEAD").strip()
    assert int(commits) >= 100, f"커밋 {commits}개: 이력이 합쳐졌을 수 있음"
    merges = [line for line in _git("log", "--merges", "--format=%s").splitlines() if line.startswith("Merge pull request #")]
    assert len(merges) >= 10, f"PR 병합 커밋 {len(merges)}개"
    authors = set(_git("log", "--format=%an").splitlines())
    assert len(authors) >= 4, f"작성자 {len(authors)}명"


# =============================================================================
# I-6 ~ I-9 docs/ 무결성 증빙
# =============================================================================
def test_int6_pytest_capture_in_docs():
    """pytest 전체 통과 캡처가 docs/ 아래에 있다."""
    captures = sorted(DOCS_DIR.rglob("*pytest*all_pass*.png"))
    assert captures, "docs/ 아래에 pytest 전체 통과 캡처(*pytest*all_pass*.png)가 없음"


@pytest.mark.xfail(strict=True, reason="I-7: docs/integration_test_results.md(E2E 실행 기록)가 아직 없다")
def test_int7_e2e_results_cover_all_scenarios():
    """E2E-01~12 모두 실행 기록이 있다: 실제 결과가 비어 있지 않고 판정은 Pass/Fail, Fail이면 조치가 있다."""
    assert E2E_RESULTS.is_file(), "docs/integration_test_results.md 없음"
    rows = {row[0]: row for row in _md_table_rows(E2E_RESULTS.read_text(encoding="utf-8")) if row[0] in E2E_IDS}
    assert sorted(set(E2E_IDS) - set(rows)) == [], "실행 기록이 없는 시나리오"
    problems = {}
    for scenario, (_id, date, env, actual, verdict, action, *_rest) in rows.items():
        if not (date and env and actual):
            problems[scenario] = "실행일, 실행 환경, 실제 결과 중 빈 칸"
        elif verdict not in ("Pass", "Fail"):
            problems[scenario] = f"판정 '{verdict}' (Pass 또는 Fail)"
        elif verdict == "Fail" and not action:
            problems[scenario] = "Fail인데 조치가 비어 있음"
    assert problems == {}


@pytest.mark.xfail(strict=True, reason="I-8: docs/cross_test_issues.md(교차 테스트 이슈와 조치)가 아직 없다")
def test_int8_cross_test_issues_have_actions():
    """교차 테스트 이슈가 모두 docs에 있고, 이슈마다 조치 내용(또는 미조치 사유)과 상태가 적혀 있다."""
    assert CROSS_TEST_DOC.is_file(), "docs/cross_test_issues.md 없음"
    rows = {}
    for row in _md_table_rows(CROSS_TEST_DOC.read_text(encoding="utf-8")):
        found = re.fullmatch(r"\[?#(\d+)\]?(\(.*\))?", row[0])
        if found:
            rows[int(found.group(1))] = row
    assert sorted(set(CROSS_TEST_ISSUES) - set(rows)) == [], "문서에 없는 이슈"
    empty = [number for number, (_no, _title, _kind, action, status, *_rest) in rows.items() if not (action and status)]
    assert empty == [], "조치 내용이나 상태가 빈 이슈"


MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def test_int9_docs_links_resolve():
    """docs/의 마크다운이 가리키는 상대 경로 파일과 이미지가 모두 저장소에 있다 (깨진 증빙 링크 없음)."""
    broken = {}
    for doc in sorted(DOCS_DIR.rglob("*.md")):
        for target in MD_LINK.findall(doc.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:|#", target):
                continue  # 웹 주소, 문서 안 앵커
            path = (doc.parent / target.split("#", 1)[0]).resolve()
            if not path.exists():
                broken.setdefault(str(doc.relative_to(REPO_ROOT)), []).append(target)
    assert broken == {}
