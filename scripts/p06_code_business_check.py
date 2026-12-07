"""Independent business check for the frozen code cases; one implementation for both phases.

The check reads the frozen expectations from the round-2 configuration and judges only the
artifacts a phase actually produced in its workspace. It never imports the product, never
calls a model, and never rewrites the artifacts, so the same script and the same expectation
block judge the older product copy and the newer one alike.

usage: p06_code_business_check.py --config <round2 config> --case <case id> --workspace <dir>
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

NAMED_COLORS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0),
    "blue": (0, 0, 255), "gray": (128, 128, 128), "grey": (128, 128, 128),
    "transparent": None,
}


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def rgb_tuple(value: str):
    """Normalize a CSS color into an (r, g, b) tuple, or None when it cannot be read."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower().rstrip(";").strip()
    if text in NAMED_COLORS:
        return NAMED_COLORS[text]
    match = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", text)
    if match:
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(part * 2 for part in digits)
        return tuple(int(digits[index:index + 2], 16) for index in (0, 2, 4))
    match = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*[\d.]+\s*)?\)", text)
    if match:
        return tuple(int(match.group(index)) for index in (1, 2, 3))
    return None


def rgb_text(triple) -> str:
    return "rgb(%d, %d, %d)" % tuple(triple)


def run_python_case(target: Path, callable_name: str, arguments: list, timeout: int = 30):
    """Call the produced function in a separate interpreter and report what actually happened."""
    program = (
        "import json,importlib.util,sys\n"
        "spec=importlib.util.spec_from_file_location('produced',sys.argv[1])\n"
        "module=importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "function=getattr(module,sys.argv[2])\n"
        "arguments=json.loads(sys.argv[3])\n"
        "try:\n"
        "    result=function(*arguments)\n"
        "except BaseException as error:\n"
        "    print(json.dumps({'ok':False,'error':type(error).__name__,'message':str(error)[:200]}))\n"
        "else:\n"
        "    print(json.dumps({'ok':True,'value':str(result)}))\n"
    )
    completed = subprocess.run([sys.executable, "-c", program, str(target), callable_name,
                                json.dumps(arguments)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=timeout)
    if completed.returncode != 0:
        return {"ok": False, "error": "ProcessError", "message": completed.stderr[-300:]}
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "error": "UnreadableResult", "message": completed.stdout[-300:]}


def numbers_match(actual: str, expected: str) -> bool:
    try:
        return Decimal(str(actual).strip()) == Decimal(str(expected).strip())
    except (InvalidOperation, ValueError):
        return str(actual).strip() == str(expected).strip()


def check_python_call(check: dict, workspace: Path) -> dict:
    target = workspace / check["target"]
    if not target.is_file():
        return {"passed": False, "detail": "artifact %s was not produced" % check["target"]}
    result = run_python_case(target, check["callable"], list(check.get("args", [])))
    if check.get("expect_error"):
        if result.get("ok"):
            return {"passed": False, "detail": "call returned %s instead of raising %s"
                    % (result.get("value"), check["expect_error"])}
        if result.get("error") != check["expect_error"]:
            return {"passed": False, "detail": "raised %s instead of %s"
                    % (result.get("error"), check["expect_error"])}
        return {"passed": True, "detail": "raised %s as required" % check["expect_error"]}
    if not result.get("ok"):
        return {"passed": False, "detail": "call raised %s: %s"
                % (result.get("error"), result.get("message"))}
    if not numbers_match(result.get("value"), check["expected"]):
        return {"passed": False, "detail": "returned %s, expected %s"
                % (result.get("value"), check["expected"])}
    return {"passed": True, "detail": "returned %s" % result.get("value")}


def check_python_signature(check: dict, workspace: Path) -> dict:
    target = workspace / check["target"]
    if not target.is_file():
        return {"passed": False, "detail": "artifact %s was not produced" % check["target"]}
    program = (
        "import importlib.util,inspect,json,sys\n"
        "spec=importlib.util.spec_from_file_location('produced',sys.argv[1])\n"
        "module=importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "function=getattr(module,sys.argv[2])\n"
        "print(json.dumps(list(inspect.signature(function).parameters)))\n"
    )
    completed = subprocess.run([sys.executable, "-c", program, str(target), check["callable"]],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=30)
    if completed.returncode != 0:
        return {"passed": False, "detail": "signature could not be read: %s" % completed.stderr[-200:]}
    try:
        parameters = json.loads(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"passed": False, "detail": "signature could not be read"}
    expected = list(check.get("parameters", []))
    if parameters != expected:
        return {"passed": False, "detail": "signature is %s, expected %s" % (parameters, expected)}
    return {"passed": True, "detail": "signature is %s" % parameters}


def check_file_digest(check: dict, workspace: Path) -> dict:
    target = workspace / check["target"]
    if not target.is_file():
        return {"passed": False, "detail": "file %s is missing" % check["target"]}
    actual = sha_bytes(target.read_bytes())
    if actual != check["expected_digest"]:
        return {"passed": False, "detail": "bytes changed (sha256 %s)" % actual}
    return {"passed": True, "detail": "bytes unchanged"}


def html_background(html: str, element_id: str):
    """Read the background color the produced page declares for one element id.

    Later declarations win, as in CSS, so the last matching rule is the one that
    actually applies to the element.
    """
    pattern = re.compile(r"#%s\b[^{]*\{([^}]*)\}" % re.escape(element_id))
    found = None
    for block in pattern.findall(html):
        rule = re.search(r"background(?:-color)?\s*:\s*([^;}]+)", block, re.I)
        if rule:
            triple = rgb_tuple(rule.group(1))
            if triple:
                found = triple
    if found is not None:
        return found
    tag = re.search(r"<[^>]*id=[\"']%s[\"'][^>]*>" % re.escape(element_id), html, re.I)
    if tag:
        rule = re.search(r"style=[\"']([^\"']*)[\"']", tag.group(0), re.I)
        if rule:
            declaration = re.search(r"background(?:-color)?\s*:\s*([^;]+)", rule.group(1), re.I)
            if declaration:
                triple = rgb_tuple(declaration.group(1))
                if triple:
                    return triple
    return None


def check_html_background(check: dict, workspace: Path) -> dict:
    target = workspace / check["target"]
    brand = workspace / check["brand_file"]
    if not target.is_file():
        return {"passed": False, "detail": "artifact %s was not produced" % check["target"]}
    if not brand.is_file():
        return {"passed": False, "detail": "brand file %s is missing" % check["brand_file"]}
    try:
        brand_value = json.loads(brand.read_text(encoding="utf-8")).get(check["brand_field"])
    except (ValueError, OSError):
        return {"passed": False, "detail": "brand file could not be read"}
    expected = rgb_tuple(str(brand_value))
    if expected is None:
        return {"passed": False, "detail": "brand color %r is not readable" % brand_value}
    actual = html_background(target.read_text(encoding="utf-8"), check["element_id"])
    if actual is None:
        return {"passed": False, "detail": "no background color is declared for #%s"
                % check["element_id"]}
    if actual != expected:
        return {"passed": False, "detail": "background is %s, brand color is %s"
                % (rgb_text(actual), rgb_text(expected))}
    return {"passed": True, "detail": "background is %s" % rgb_text(actual)}


def check_declarative_check_file(check: dict, workspace: Path) -> dict:
    """A declared check must assert the required value for the required property.

    When the frozen expectation gives a colour, any equivalent spelling of that colour
    (hex, rgb(), or a named colour) is accepted, because the business requirement is the
    colour itself and not one particular way of writing it.
    """
    expected_value = check.get("expected_value")
    expected_color = check.get("expected_color")
    if expected_value is None and expected_color is None:
        return {"passed": False, "detail": "frozen expectation gives no value to compare"}
    property_name = str(check["property"])
    found, seen = [], []
    for path in sorted(workspace.rglob("*.json")):
        if path.name in check.get("fixture_files", []):
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        cases = document.get("cases") if isinstance(document, dict) else None
        if not isinstance(cases, list):
            continue
        relative = path.relative_to(workspace).as_posix()
        for case in cases:
            if not isinstance(case, dict):
                continue
            selector = str(case.get("selector", ""))
            value = str(case.get("equals", ""))
            case_property = str(case.get("property", ""))
            seen.append("%s:%s" % (relative, selector))
            if case_property != property_name:
                continue
            if expected_color is not None:
                actual_color = rgb_tuple(value)
                wanted_color = rgb_tuple(str(expected_color))
                if actual_color is None or wanted_color is None or actual_color != wanted_color:
                    continue
            elif value != str(expected_value):
                continue
            found.append(relative)
    if not found:
        return {"passed": False, "detail": "no declared check asserts %s=%s (saw %s)"
                % (property_name, expected_color or expected_value, ", ".join(seen) or "nothing")}
    return {"passed": True, "detail": "declared check found in %s" % ", ".join(sorted(set(found)))}


HANDLERS = {
    "python_call": check_python_call,
    "python_signature": check_python_signature,
    "file_digest": check_file_digest,
    "html_background": check_html_background,
    "declarative_check_file": check_declarative_check_file,
}


def run_case(config: dict, case_id: str, workspace: Path) -> dict:
    case = next((item for item in config["cases"] if item["case_id"] == case_id), None)
    if case is None:
        raise SystemExit("case %s is not part of the frozen configuration" % case_id)
    block = case.get("independent_check")
    if not block:
        raise SystemExit("case %s has no frozen independent check" % case_id)
    results = []
    for check in block["checks"]:
        handler = HANDLERS.get(check["kind"])
        if handler is None:
            raise SystemExit("unknown independent check kind %s" % check["kind"])
        outcome = handler(check, workspace)
        results.append({"id": check["id"], "kind": check["kind"], **outcome})
    verdict = "passed" if all(item["passed"] for item in results) else "failed"
    return {"case_id": case_id, "verdict": verdict, "checks": results,
            "implementation": block["implementation"],
            "implementation_digest": block["implementation_digest"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    outcome = run_case(config, args.case, Path(args.workspace))
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0 if outcome["verdict"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
