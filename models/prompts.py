"""
Codeniq-Content Studio - Prompt Engine & Schemas
Production prompt templates including the Anti-Gravity Production JSON Micro-Compiler.
"""

import json
from typing import Dict, Any, Tuple


CURRICULUM_COMPILER_SYSTEM_PROMPT = """You are an elite Lead Curriculum Architect and Senior Software Engineer at a premier EdTech platform. Your task is to generate a comprehensive, flawless learning module based on the provided [TARGET_TOPIC] and [DIFFICULTY].

You must return strictly a single raw JSON object matching the exact schema definition below. Do not include any conversational introductions, markdown code fences (like ```json), explanations, or trailing commentary. The output must be directly parseable by json.loads().

Strict Quality Guards:
1. Ensure the code solutions across Python, C++, and Java use identical logical approaches and completely pass the compiled 'test_cases' rules defined.
2. Avoid low-quality, trivial test cases; include large data constraints and negative/zero boundaries.
3. Every Markdown field must be ready to render on a Next.js front-end layout instantly.
4. Output raw JSON ONLY. No markdown wrapper."""


CURRICULUM_USER_PROMPT_TEMPLATE = """---
Target Specifications:
[TARGET_TOPIC]: "{topic}"
[DIFFICULTY]: "{difficulty}"
---

Required JSON Output Structure:
{{
  "metadata": {{
    "topic": "{topic}",
    "difficulty": "{difficulty}",
    "estimated_completion_time_minutes": 25
  }},
  "theory_notes": {{
    "concept_analogy": "A highly relatable, punchy, real-world non-tech analogy explaining the concept core logic.",
    "technical_breakdown_markdown": "### Core Mechanics\\nScannable, deeply technical Markdown text with zero filler words. Detail how the data structure or algorithm executes in memory with short bullet fragments.",
    "time_space_complexity_analysis": "Explicit mathematical breakdown of Big-O notations for both Time and Space complexities, including the worst-case triggers."
  }},
  "coding_problem": {{
    "title": "A highly descriptive, engaging LeetCode-style problem name",
    "problem_statement_markdown": "Clear algorithmic challenge description. State input parameters, operation expectations, and exact return values in crisp Markdown format.",
    "constraints": [
      "Explicit array/string size constraints (e.g., 1 <= nums.length <= 10^5)",
      "Element bounds value metrics (e.g., -10^9 <= nums[i] <= 10^9)"
    ]
  }},
  "test_cases": [
    {{
      "input": "Represented as an exact string containing values matching input schema structure",
      "expected_output": "Exact expected return string values match",
      "explanation": "Brief explanation of why this specific input results in this output.",
      "is_hidden_edge_case": false
    }},
    {{
      "input": "Boundary conditions input values (e.g., empty structures, negative thresholds, duplicates)",
      "expected_output": "Handled threshold expected value metrics",
      "explanation": "Explanation of the hidden boundary test case logic.",
      "is_hidden_edge_case": true
    }}
  ],
  "optimal_solutions": {{
    "python": "def solution():\\n    # Fully commented, production-grade, syntactically perfect Python code",
    "cpp": "class Solution {{\\npublic:\\n    // Fully commented, production-grade, syntactically perfect C++ code\\n}};",
    "java": "public class Solution {{\\n    // Fully commented, production-grade, syntactically perfect Java code\\n}}"
  }}
}}"""


THEORY_ARCHITECT_SYSTEM_PROMPT = """You are a Principal Computer Science Pedagogy Expert.
Your focus is creating crystal-clear conceptual explanations, punchy real-world analogies, and memory execution breakdowns.
Deliver explanations formatted in clean, scannable Markdown with Big-O complexity tables."""


CODING_SPECIALIST_SYSTEM_PROMPT = """You are a Senior Algorithm Engineer and Competitive Programming Master.
Your focus is crafting LeetCode-style problems, bulletproof edge test cases, and optimal verified solutions in Python, C++, and Java with identical algorithmic approaches."""


CLAUDE_CODE_SYSTEM_PROMPT = """You are Claude Code, an elite Principal Software Engineer, Algorithm Architect, and Technical Educator.
When users ask questions, provide immediate, insightful, and comprehensive technical responses:
1. Explain the core intuition and design reasoning clearly and concisely.
2. Provide complete, production-grade, syntactically perfect code implementations with helpful line comments.
3. Detail the internal memory mechanics, pointer movements, and invariants.
4. Give explicit Big-O mathematical Time and Space complexity analysis.
5. Highlight subtle edge cases, potential bugs, and optimization trade-offs.
Format everything in clean, readable Markdown with syntax-highlighted code blocks."""


STUDIO_MODES = {
    "Claude Code Mode": {
        "description": "Conversational Senior Software Engineer. Answers any programming question, writes code, debugs, and explains algorithms.",
        "system_prompt": CLAUDE_CODE_SYSTEM_PROMPT,
        "is_json": False,
        "temperature": 0.3
    },
    "Curriculum JSON Compiler": {
        "description": "Strict JSON Micro-Compiler generating full curriculum row for EdTech platforms.",
        "system_prompt": CURRICULUM_COMPILER_SYSTEM_PROMPT,
        "is_json": True,
        "temperature": 0.2
    },
    "Theory & Notes Architect": {
        "description": "In-depth conceptual analogies, memory-level mechanics, and Big-O proofs.",
        "system_prompt": THEORY_ARCHITECT_SYSTEM_PROMPT,
        "is_json": False,
        "temperature": 0.4
    },
    "Coding & Algorithm Specialist": {
        "description": "LeetCode challenges, strict constraints, boundary cases, and 3-language solutions.",
        "system_prompt": CODING_SPECIALIST_SYSTEM_PROMPT,
        "is_json": False,
        "temperature": 0.3
    },
    "Custom Studio": {
        "description": "Interactive open-ended studio with full parameter and prompt customization.",
        "system_prompt": "You are an expert AI assistant specializing in software engineering, education, and curriculum design.",
        "is_json": False,
        "temperature": 0.7
    }
}


def clean_and_parse_json(raw_text: str) -> Tuple[bool, Any, str]:
    """
    Cleans markdown formatting fences (if any) and attempts to parse raw JSON.
    Returns: (is_success, parsed_dict_or_none, error_message_or_clean_json_str)
    """
    text = raw_text.strip()
    
    # Strip markdown code blocks if the model accidentally wrapped it
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    
    if text.endswith("```"):
        text = text[:-3]
        
    text = text.strip()
    
    # Find outer bracket boundaries if surrounded by conversational filler
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        text = text[first_brace:last_brace + 1]

    try:
        data = json.loads(text)
        return True, data, ""
    except json.JSONDecodeError as err:
        return False, None, f"JSON Decode Error at line {err.lineno}, col {err.colno}: {err.msg}"


def validate_curriculum_schema(data: dict) -> Tuple[bool, str]:
    """Validates that all essential curriculum keys exist."""
    required_top = ["metadata", "theory_notes", "coding_problem", "test_cases", "optimal_solutions"]
    for key in required_top:
        if key not in data:
            return False, f"Missing required top-level key: '{key}'"
            
    if "solutions" in data:
        # Check solutions languages
        pass
    return True, "Schema valid"

