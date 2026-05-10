"""Tests for orchestrator/parser.py."""
from __future__ import annotations

import pytest

from bmad_engine.orchestrator.parser import (
    ParsedOutput,
    parse_menu_from_response,
    parse_skill_output,
)


# ---------------------------------------------------------------------------
# parse_menu_from_response
# ---------------------------------------------------------------------------

def test_parse_bracket_menu_two_items():
    response = "Please choose:\n[BP] Brainstorm Product\n[MR] Market Research"
    menu = parse_menu_from_response(response)
    assert menu is not None
    assert len(menu) == 2
    assert menu[0] == {"code": "BP", "description": "Brainstorm Product"}
    assert menu[1] == {"code": "MR", "description": "Market Research"}


def test_parse_bracket_menu_many_items():
    response = (
        "What would you like to do?\n"
        "[BP] Brainstorm\n"
        "[MR] Market Research\n"
        "[DR] Domain Research\n"
        "[CB] Create Brief\n"
    )
    menu = parse_menu_from_response(response)
    assert menu is not None
    assert len(menu) == 4
    codes = [m["code"] for m in menu]
    assert "BP" in codes and "CB" in codes


def test_parse_bracket_menu_single_item_ignored():
    response = "Press [C] to continue."
    menu = parse_menu_from_response(response)
    assert menu is None  # Only one item, not a menu


def test_parse_bracket_menu_multi_char_code():
    response = "[BP] Brainstorm\n[MR] Research"
    menu = parse_menu_from_response(response)
    assert menu is not None
    assert menu[0]["code"] == "BP"


def test_parse_numbered_menu_three_items():
    response = (
        "Choose an option:\n"
        "1. Brainstorm ideas\n"
        "2. Market Research\n"
        "3. Domain Analysis\n"
    )
    menu = parse_menu_from_response(response)
    assert menu is not None
    assert len(menu) == 3


def test_parse_no_menu_plain_text():
    response = "Here is the analysis of your product idea. It looks promising."
    menu = parse_menu_from_response(response)
    assert menu is None


# ---------------------------------------------------------------------------
# parse_skill_output — halt detection
# ---------------------------------------------------------------------------

def test_parse_halt_stop_and_wait():
    response = "Please describe your target market.\n\nSTOP and WAIT for user input"
    result = parse_skill_output(response, expected=["menu", "chat"])
    assert result.kind == "user_input_required"
    assert "target market" in (result.question or "").lower()


def test_parse_halt_wait_for_input():
    response = "What is your project name?\nWait for user input"
    result = parse_skill_output(response, expected=["menu", "chat"])
    assert result.kind == "user_input_required"


def test_parse_halt_case_insensitive():
    response = "HALT AND WAIT for more info"
    result = parse_skill_output(response, expected=["chat"])
    assert result.kind == "user_input_required"


# ---------------------------------------------------------------------------
# parse_skill_output — menu detection
# ---------------------------------------------------------------------------

def test_parse_menu_detected():
    response = (
        "Hello! I am Mary, your analyst.\n\n"
        "[BP] Brainstorm Product\n"
        "[MR] Market Research\n"
        "[DR] Domain Research\n"
    )
    result = parse_skill_output(response, expected=["menu", "chat"])
    assert result.kind == "menu"
    assert result.has_menu is True
    assert result.menu is not None
    assert len(result.menu) == 3


# ---------------------------------------------------------------------------
# parse_skill_output — completion markers
# ---------------------------------------------------------------------------

def test_parse_workflow_complete():
    response = "All steps done.\n\nWORKFLOW COMPLETE"
    result = parse_skill_output(response, expected=["document_section"])
    assert result.kind == "skill_complete"


def test_parse_skill_complete_marker():
    response = "SKILL COMPLETE — the brief has been saved."
    result = parse_skill_output(response, expected=["document_section"])
    assert result.kind == "skill_complete"


def test_parse_finalize_marker():
    response = "FINALIZE the document now."
    result = parse_skill_output(response, expected=["document_section"])
    assert result.kind == "skill_complete"


# ---------------------------------------------------------------------------
# parse_skill_output — defaults
# ---------------------------------------------------------------------------

def test_parse_default_document_section():
    response = "# Product Requirements\n\n## Overview\nThis is a great product."
    result = parse_skill_output(response, expected=["document_section"])
    assert result.kind == "document_section"
    assert result.content == response


def test_parse_default_chat():
    response = "I understand. Let me help you with that."
    result = parse_skill_output(response, expected=["chat"])
    assert result.kind == "chat"
    assert result.content == response


# ---------------------------------------------------------------------------
# Priority: halt > menu > completion > default
# ---------------------------------------------------------------------------

def test_halt_beats_menu():
    # Response has both a halt phrase AND a menu — halt wins
    response = (
        "[BP] Brainstorm\n[MR] Research\n\n"
        "STOP and WAIT for user input"
    )
    result = parse_skill_output(response, expected=["menu", "chat"])
    assert result.kind == "user_input_required"
