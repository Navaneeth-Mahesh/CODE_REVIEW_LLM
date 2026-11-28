def build(context: str, coverage: str) -> str:
    return f"""Describe this project for a developer who has never seen it.

Return: a short summary, its purpose, a list of what the application does, how it works end to end, its main
components (only with files that appear below), notes useful to a learner, and caveats about anything you could
not determine.

Coverage: {coverage}

{context}"""
