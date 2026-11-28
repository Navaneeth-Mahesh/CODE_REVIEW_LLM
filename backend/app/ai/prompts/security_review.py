def build(context: str, known: str) -> str:
    return f"""Review the numbered source files below for security weaknesses: injection, unsafe input handling,
authentication and authorisation gaps, exposed sensitive data and insecure patterns.

Rules:
- Report at most 12 suggestions, only ones tied to a specific file path and line number shown below.
- Explain the condition under which each would be exploitable. Do not claim certainty you do not have.
- Do not repeat these findings already reported by static analysis:
{known or "(none)"}
- Use kind "security". Leave improvements empty unless they concern security.

{context}"""
