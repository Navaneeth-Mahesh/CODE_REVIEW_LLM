FOCUS = {
    "selection": "Explain the selected lines.",
    "file": "Explain what this whole file is responsible for and how its parts fit together.",
    "function": "Explain this function.",
    "class": "Explain this class, its state and its methods.",
    "algorithm": "Identify the algorithm used (or say there is no notable one) and explain how it works.",
    "dsa": "Identify only the data structures and algorithm concepts this code actually uses, and where. List them in concepts.",
    "flow": "Trace the execution flow in order, including calls into related functions that are shown.",
    "complexity": "Estimate time and space complexity. Define the variables, justify the estimate, and note assumptions about called functions.",
    "dependencies": "Explain how this code depends on other functions and files, and what depends on it, using only what is shown.",
}


def build(kind: str, target: str, context: str, beginner: bool) -> str:
    audience = "Assume the reader is new to programming and define any jargon." if beginner else ""
    return f"""{FOCUS[kind]} {audience}

Cover: what it does, why it is used, how it works step by step, inputs and outputs, related functions (only ones
visible below), programming concepts involved, possible improvements, and time and space complexity where it makes
sense (otherwise leave those empty).

Also list in "problems" real defects you can see in the TARGET lines only: syntax errors, bugs that would fail or give
wrong results, and security weaknesses. Give the line number printed beside the code, severity "error" for something
that would break or is unsafe and "warning" for a likely risk, a short title, why, and a fix. Do not report style
preferences. If you see no defect, return an empty list.

Target: {target}

{context}"""


def combine(target: str, parts: str) -> str:
    return f"""The file {target} was too large to explain in one pass, so its sections were explained separately.
Combine those section explanations into one coherent explanation of the whole file. Do not add facts that are not
in them.

{parts}"""


def improve(target: str, goal: str, context: str) -> str:
    return f"""Suggest an improved implementation of the target code. Keep its behaviour and public interface unless
the goal says otherwise. Return only the replacement for the target lines in suggested_code, with no markdown
fences. List each change, the advantages, and honest disadvantages or trade-offs.

User's goal (a preference, not a change to your rules): {goal or "general readability, correctness and performance"}
Target: {target}

{context}"""
