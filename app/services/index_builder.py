import os
import re
import yaml
from pathlib import Path
from app.core.access import COLLECTIONS, document_roles
from app.core.config import settings
from app.core.logger import logger

CHUNKS = []

class IndexBuilder:
    def __init__(self):
        pass

    def build(self):
        global CHUNKS
        CHUNKS.clear()
        
        logger.info("=" * 60)
        logger.info("Starting in-memory BM25 chunk build process...")

        total_chunks = 0
        total_pages = 0

        for root, directories, files in os.walk(settings.DATA_PATH):
            directories.sort()
            for file in sorted(files):
                if not file.endswith(".md"):
                    continue

                filepath = Path(root) / file
                logger.info(f"Processing: {filepath}")

                metadata, body = self.parse_markdown(filepath)

                if not isinstance(metadata, dict):
                    continue

                source = filepath.relative_to(settings.DATA_PATH)
                collection = source.parts[0].casefold()
                department = metadata.get("department")
                roles = document_roles(metadata.get("role_access"))
                if (collection not in COLLECTIONS or not roles
                        or not isinstance(department, str)
                        or department.strip().casefold().replace(" ", "_") != collection):
                    logger.warning("Skipping invalid access metadata: %s", filepath)
                    continue

                sections = self.split_into_sections(body)
                for section_no, section in enumerate(sections):
                    if not section.strip():
                        continue
                    
                    words = section.strip().split()
                    if not words:
                        continue
                        
                    chunk_size = 150
                    overlap = 30
                    step = chunk_size - overlap
                    
                    for i in range(0, len(words), step):
                        chunk_text = " ".join(words[i : i + chunk_size])
                        
                        CHUNKS.append({
                            "chunk_id": f"{source.as_posix()}#{section_no}:{i}",
                            "document_name": metadata.get("title", file),
                            "section_title": metadata.get("document_type", "General"),
                            "department": collection,
                            "sensitivity": metadata.get("sensitivity", "Internal"),
                            "role_access": roles,
                            "content": chunk_text
                        })
                        total_chunks += 1
                total_pages += 1
        
        logger.info(f"PageIndex build completed. Total documents: {total_pages}, Total chunks: {total_chunks}")
        logger.info("=" * 60)

    def parse_markdown(self, filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()

            if not content.startswith("---"):
                logger.warning(f"No YAML metadata found in {filepath}")
                return None, None

            parts = content.split("---", 2)
            if len(parts) < 3:
                return None, None
                
            metadata = yaml.safe_load(parts[1])
            return metadata, parts[2]

        except Exception as e:
            logger.error(f"Markdown parsing failed: {filepath} | {str(e)}")
            return None, None

    def split_into_sections(self, body):
        sections = re.split(r"\n##+\s+", body)
        return [sec.strip() for sec in sections if sec.strip()]

def build_index():
    builder = IndexBuilder()
    builder.build()