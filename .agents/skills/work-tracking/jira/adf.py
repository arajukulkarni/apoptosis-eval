"""Small helpers for composing readable Jira Cloud descriptions in ADF.

Use these helpers when creating or updating Jira issues through REST API v3.
Keep issue descriptions self-contained. See the WBSO skill's
"Jira: Authoring Self-Contained Issues" section for content and reference rules.
"""

from __future__ import annotations


def text(value: str, *, strong: bool = False) -> dict:
    """Create an ADF text node, optionally bold."""
    node = {"type": "text", "text": value}
    if strong:
        node["marks"] = [{"type": "strong"}]
    return node


def paragraph(value: str) -> dict:
    """Create a paragraph containing plain text."""
    return {"type": "paragraph", "content": [text(value)]}


def heading(value: str, level: int = 2) -> dict:
    """Create a heading. Jira ADF supports heading levels 1 through 6."""
    if level < 1 or level > 6:
        raise ValueError("ADF heading level must be between 1 and 6")
    return {
        "type": "heading",
        "attrs": {"level": level},
        "content": [text(value)],
    }


def bullet_list(items: list[str]) -> dict:
    """Create a bullet list from non-empty strings."""
    return {
        "type": "bulletList",
        "content": [
            {"type": "listItem", "content": [paragraph(item)]}
            for item in items
            if item.strip()
        ],
    }


def ordered_list(items: list[str]) -> dict:
    """Create a numbered list from non-empty strings."""
    return {
        "type": "orderedList",
        "attrs": {"order": 1},
        "content": [
            {"type": "listItem", "content": [paragraph(item)]}
            for item in items
            if item.strip()
        ],
    }


def document(*nodes: dict) -> dict:
    """Wrap ADF block nodes in a Jira document."""
    return {"type": "doc", "version": 1, "content": list(nodes)}


def story_description(
    *,
    user_story: str,
    context: str,
    scope: str,
    acceptance_criteria: list[str],
    definition_of_done: list[str],
    dependencies: list[str] | None = None,
) -> dict:
    """Create a readable, self-contained Story description in ADF.

    The issue should include all requirements needed to understand and complete
    the Story. Dependency keys may be listed, but do not substitute for this
    Story's own context or acceptance criteria.
    """
    return document(
        heading("User story"),
        paragraph(user_story),
        heading("Context"),
        paragraph(context),
        heading("Scope"),
        paragraph(scope),
        heading("Acceptance criteria"),
        bullet_list(acceptance_criteria),
        heading("Definition of Done"),
        bullet_list(definition_of_done),
        heading("Dependencies"),
        bullet_list(dependencies or ["None."]),
    )


def epic_description(
    *,
    outcome: str,
    context: str,
    scope: list[str],
    acceptance_criteria: list[str],
    definition_of_done: list[str],
) -> dict:
    """Create a readable, self-contained Epic description in ADF."""
    return document(
        heading("Epic outcome"),
        paragraph(outcome),
        heading("Context"),
        paragraph(context),
        heading("Scope"),
        bullet_list(scope),
        heading("Epic acceptance criteria"),
        bullet_list(acceptance_criteria),
        heading("Epic Definition of Done"),
        bullet_list(definition_of_done),
    )
