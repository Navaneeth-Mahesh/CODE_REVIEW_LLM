def question(context: str, text: str, coverage: str) -> str:
    return f"""Project material retrieved for this question. {coverage}

{context}

Question: {text}

Answer using the material above. Refer to files as `path/to/file.ext` or `path/to/file.ext:line`. Use short
paragraphs and fenced code blocks where helpful. If the answer is not in the material, say so and name what you
would need to see."""


def readme(context: str) -> str:
    return f"""Write a README.md for this project in GitHub Markdown: title, overview, features, tech stack, project
structure, setup and usage, and configuration. Only state setup commands that the manifests or code support; mark
anything unverifiable as "to be confirmed". Put the document in the markdown field.

{context}"""
