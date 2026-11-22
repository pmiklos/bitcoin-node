---
name: python-coding-standards
description: >-
  Project-specific Python coding and readability standards. Use whenever writing,
  modifying, refactoring, or reviewing Python code in this repository.
---

# Python Coding Standards

Follow these guidelines strictly for all Python code written or modified in this repository.

## Core Principles

1. **Prefer boring, readable code over clever code**:
   - Write straightforward, linear control flow with shallow nesting.
   - Avoid tricky idioms, dense nested comprehensions, dynamic attribute magic, or metaprogramming.
   - Optimize for a reader who does not write Python every day.

2. **Follow SOLID principles (especially Single Responsibility)**:
   - Give every module, class, and function one clear, well-defined responsibility.
   - Keep protocol clients, configuration loading, filesystem preparation, process orchestration, and test assertions in separate focused modules.
   - Keep functions short and single-purpose; extract helper functions with descriptive names when a block does a distinct step.

3. **Follow idiomatic Python best practices**:
   - Follow PEP 8 formatting and conventions.
   - Add explicit type annotations to all function parameters, return types, and class attributes.
   - Use `@dataclass(frozen=True)` for structured value objects instead of passing untyped dicts or tuples.
   - Use `pathlib.Path` for filesystem paths.
   - Use context managers (`with`) for sockets, files, connections, and lifecycle-managed resources.
   - Raise explicit, domain-specific exception classes rather than bare `Exception` or `RuntimeError`.

4. **Use clear, consistent, domain-matching names**:
   - Avoid cryptic abbreviations (`cfg`, `res`, `txid`, `addr`, `env`, `gbt`, `csj`).
   - Use full, consistent domain terms (`configuration`, `response`, `transaction_id`, `recipient_address`, `block_template`, `block_height`).

5. **Write self-explanatory code instead of comments**:
   - Do not add comments that narrate what the code already says.
   - Only write a comment when an external constraint or non-obvious quirk requires explaining *why* something is done a certain way.
