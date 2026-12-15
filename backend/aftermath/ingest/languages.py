"""Language detection by file name, extension and shebang."""

from __future__ import annotations

from pathlib import PurePosixPath

EXTENSIONS: dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".pyx": "Cython",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".swift": "Swift",
    ".m": "Objective-C",
    ".dart": "Dart",
    ".lua": "Lua",
    ".r": "R",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sass": "SCSS",
    ".less": "Less",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".ini": "INI",
    ".cfg": "INI",
    ".xml": "XML",
    ".md": "Markdown",
    ".mdx": "Markdown",
    ".rst": "reStructuredText",
    ".txt": "Text",
    ".proto": "Protobuf",
    ".graphql": "GraphQL",
    ".gql": "GraphQL",
    ".tf": "HCL",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".erl": "Erlang",
    ".hs": "Haskell",
    ".clj": "Clojure",
    ".jl": "Julia",
    ".zig": "Zig",
    ".ipynb": "Jupyter Notebook",
}

FILENAMES: dict[str, str] = {
    "Dockerfile": "Dockerfile",
    "Makefile": "Makefile",
    "CMakeLists.txt": "CMake",
    "Gemfile": "Ruby",
    "Rakefile": "Ruby",
    "Jenkinsfile": "Groovy",
    "Procfile": "Procfile",
}

SHEBANGS: dict[str, str] = {
    "python": "Python",
    "node": "JavaScript",
    "bash": "Shell",
    "sh": "Shell",
    "zsh": "Shell",
    "ruby": "Ruby",
    "perl": "Perl",
    "deno": "TypeScript",
}

# Languages that count as source code (vs. config / docs) for the language bar.
CODE_LANGUAGES = {
    "Python",
    "Cython",
    "JavaScript",
    "TypeScript",
    "Java",
    "Kotlin",
    "Scala",
    "Go",
    "Rust",
    "Ruby",
    "PHP",
    "C#",
    "C",
    "C++",
    "Swift",
    "Objective-C",
    "Dart",
    "Lua",
    "R",
    "Shell",
    "PowerShell",
    "SQL",
    "HTML",
    "CSS",
    "SCSS",
    "Less",
    "Vue",
    "Svelte",
    "Elixir",
    "Erlang",
    "Haskell",
    "Clojure",
    "Julia",
    "Zig",
    "Perl",
    "Groovy",
    "HCL",
    "Dockerfile",
    "Makefile",
}


def detect_language(path: str, first_line: str | None = None) -> str | None:
    p = PurePosixPath(path)
    if p.name in FILENAMES:
        return FILENAMES[p.name]
    if p.name.startswith("Dockerfile"):
        return "Dockerfile"
    lang = EXTENSIONS.get(p.suffix.lower())
    if lang:
        return lang
    if first_line and first_line.startswith("#!"):
        parts = first_line[2:].strip().split()
        if parts:
            interp = parts[0].rsplit("/", 1)[-1]
            if interp == "env" and len(parts) > 1:
                interp = parts[1]
            for key, value in SHEBANGS.items():
                if interp == key or interp.startswith(key):
                    return value
    return None


def is_code(language: str | None) -> bool:
    return language in CODE_LANGUAGES
