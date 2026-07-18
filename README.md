# Obsidian Wiki Manager

English | [中文](./README.zh.md)

Obsidian Wiki Manager is an agent skill for people who want an Obsidian vault that can be safely initialized, connected, searched, and maintained over time. It turns scattered notes and clippings into a traceable AI-managed Wiki while keeping raw sources, personal context, project files, and protected folders under explicit ownership rules.

It is designed for new vaults and existing vaults. You can start with a dry-run setup, ingest selected material, build source summaries, concepts, and topics, enrich pages with controlled tags and links, inspect knowledge health, and find facts that may need re-verification.

## Who Is This For?

- Obsidian users who want an AI-maintained personal Wiki without giving the agent unrestricted write access
- Codex or Claude Code users who need a repeatable knowledge-ingestion and maintenance workflow
- Writers, creators, researchers, and product builders who want knowledge to remain traceable to real sources
- Existing-vault owners who want incremental improvement without reorganizing their top-level folders

## What It Does

The skill separates your vault into functional ownership zones: Inbox and Sources remain user-owned and read-only; the AI maintains only the configured Wiki; personal Context is loaded by task; system rules and reports live in a visible manager directory.

All consequential workflows are preview-first. Scripts handle deterministic work such as path validation, hashing, state tracking, indexing, citation checks, and health reports. The agent remains responsible for semantic decisions such as whether a source is worth ingesting, whether evidence changes an existing conclusion, and whether a new topic should be created.

## Core Capabilities

| Capability | What it helps you do |
|---|---|
| Safe vault setup | Inspect a blank or existing vault, preview changes, and create only missing manager structures without overwriting conflicting files |
| Incremental ingestion | Detect new, changed, moved, or missing source files with hashes and process only selected material |
| Traceable AI Wiki | Build source summaries, concepts, topics, and indexes that link back to real evidence |
| Knowledge retrieval | Search managed Wiki pages first, optionally expand to configured read-only product or Feishu roots, and validate citations |
| Tags and relationships | Apply controlled tags and explicit knowledge relationships without changing raw sources |
| Project feedback | Review one user-selected Product file and propose reusable knowledge without modifying the project |
| Freshness audit | Find dynamic claims that may need re-verification without automatically declaring them wrong |
| Health and recovery | Report broken links, state drift, schema issues, and rule drift; preview controlled backup, migration, restore, and repair operations |

## Platform Compatibility

Designed for Codex and Claude Code. Codex has been tested on macOS and Windows. Claude Code, Linux, and OpenClaw have not been tested in this release.

## Install

Send this to your Agent:

```text
Install this Skill for me:
https://github.com/chemny/obsidian-wiki-manager
```

The Agent will choose the installation method for the current client, check Python, and verify that the Skill loads.

## Quick Start

Ask your agent:

```text
Use obsidian-wiki-manager to inspect my Obsidian vault. Show me a dry-run setup plan only; do not modify any files.
```

Expected result: a read-only report describing the detected vault mode, candidate paths, proposed manager structure, conflicts, and the exact confirmation required before writing.

## Usage Examples

```text
Use obsidian-wiki-manager to run a complete health check on my knowledge base. Generate a report only and do not fix anything.
```

```text
Update my knowledge base. Show me the pending queue first and ask which sources should be ingested.
```

```text
Query my knowledge base: How can Codex and Obsidian form a self-growing knowledge system? Cite the real Wiki pages you used.
```

```text
Check knowledge freshness. Generate the re-verification report without changing Wiki pages.
```

## How It Works

```mermaid
flowchart LR
    A["Inbox and Sources<br/>user-owned, read-only"] --> B["Agent semantic review"]
    B --> C["AI Wiki<br/>sources, concepts, topics"]
    C --> D["Search, writing, and projects"]
    D --> E["Feedback and freshness review"]
    E --> C
    F["Wiki Manager<br/>rules, state, reports"] --> B
    F --> C
```

The Python scripts use only the standard library. They provide safe filesystem boundaries and deterministic validation; they do not replace the agent's semantic judgment and they do not run as a background service.

## Safety Boundaries

It will not:

- move, rename, overwrite, or delete Inbox and Source files during normal knowledge workflows;
- modify `.obsidian/`, configured excluded roots, Product files, or Feishu content;
- ingest every new file automatically;
- turn queries or health checks into write operations;
- silently overwrite conflicting conclusions;
- perform schema migration, restore, or repair without an explicit preview and confirmation flow.

## Repository Structure

```text
obsidian-wiki-manager/
├── SKILL.md
├── README.md
├── README.zh.md
├── LICENSE
├── agents/
│   └── openai.yaml
├── assets/
│   └── vault/
│       ├── 首页.md
│       ├── AGENTS.md
│       ├── CLAUDE.md
│       ├── 20-Wiki/index.md
│       ├── 30-Context/
│       └── 90-Wiki-Manager/
├── references/
├── scripts/
└── tests/
```

The installer uses `assets/vault/首页.md`, `assets/vault/AGENTS.md`, `assets/vault/CLAUDE.md`, `assets/vault/20-Wiki/index.md`, `assets/vault/30-Context/Profile.md`, `assets/vault/30-Context/Writing-Style.md`, `assets/vault/30-Context/Audience.md`, `assets/vault/30-Context/Preferences.md`, `assets/vault/90-Wiki-Manager/README.md`, `assets/vault/90-Wiki-Manager/config.yaml`, and `assets/vault/90-Wiki-Manager/tag-taxonomy.json` as the portable vault starter set.

## Requirements

- Python 3.10 or newer
- An agent with permission to read the selected Obsidian vault
- Obsidian for normal vault use; Obsidian does not need to be running for the filesystem checks
- No third-party Python packages are required
- Network access is not required unless the user explicitly asks the agent to verify current external facts

## License

MIT. Copyright (c) 2026 chemny. See [LICENSE](./LICENSE).

### Compatibility Notice

Obsidian, Codex, OpenAI, Claude, Anthropic, and other product names are used only to describe compatibility. This project is not affiliated with or endorsed by those companies.
