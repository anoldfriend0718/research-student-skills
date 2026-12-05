# Offline Testing

Run from this skill folder in the public checkout or with all three delegate skills installed as siblings:

```text
python scripts/validate_unified_skill.py .
```

The validator compiles both Python files and checks the default router output against synthetic inputs. It tests the complete and incomplete CNKI queue, publisher hosts and lookalikes, DOI and public scholarly URLs, paper title and topic discovery, reading from a local file or pasted text, and ambiguous inputs.

For every workflow, it checks the emitted delegate name, a readable reference target, confidence and reason. It also compares manifest routes with the expected public delegates and checks that each delegate's folder and frontmatter names agree. It performs no downloads or browser automation.
