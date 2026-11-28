def build(context: str, known: str) -> str:
    return f"""Review the numbered source files below for logic errors, likely runtime failures, performance
problems and poor practices that a rule-based linter would miss.

Rules:
- Report at most 12 suggestions, only ones tied to a specific file path and line number shown below.
- These are suggestions to verify, so describe them as possibilities unless the code makes them certain.
- Do not repeat these findings already reported by static analysis:
{known or "(none)"}
- Also list up to 6 project-level improvements.
- Use kind "quality".

{context}"""
