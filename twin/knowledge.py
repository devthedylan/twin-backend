from dataclasses import dataclass
from pathlib import Path

DEFAULT_KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge_base"

GROUP_ORDER = {
    "experience": 1,
    "education": 2,
    "interests": 3,
}


@dataclass
class KnowledgeSnapshot:
    text: str
    source_paths: tuple[str, ...]


def load_knowledge_snapshot(base_dir=DEFAULT_KNOWLEDGE_DIR):

    # 1. Find all Markdown files, excluding example.md
    files = []

    for path in base_dir.rglob("*.md"):
        if path.is_file() and path != base_dir / "example.md":
            files.append(path)

    if not files:
        raise RuntimeError("No knowledge documents found")

    # 2. Sort the files
    def sort_key(path):
        relative_path = path.relative_to(base_dir)
        source = relative_path.as_posix()

        if source == "personality.md":
            return (0, source)

        folder = relative_path.parts[0]
        order = GROUP_ORDER.get(folder, 4)

        return (order, source)

    files.sort(key=sort_key)

    # 3. Read each file and add labels around its content
    documents = []
    source_paths = []

    for path in files:
        source = path.relative_to(base_dir).as_posix()

        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise RuntimeError(f"Could not read {source}: {error}")

        if not content.endswith("\n"):
            content += "\n"

        document = (
            f"--- BEGIN KNOWLEDGE DOCUMENT: {source} ---\n"
            f"{content}"
            f"--- END KNOWLEDGE DOCUMENT: {source} ---"
        )

        documents.append(document)
        source_paths.append(source)

    # 4. Combine everything into one KnowledgeSnapshot
    return KnowledgeSnapshot(
        text="\n\n".join(documents) + "\n",
        source_paths=tuple(source_paths),
    )
