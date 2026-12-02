# Data Agent

**An AI-powered data agent and research workflow built with Python, LangGraph, FastAPI, and React.**

> **Work in progress** — This project is under active development. Its architecture, features, and implementation may change.

## Overview

Data Agent is an experimental project focused on building an AI-powered system capable of researching information, analyzing evidence, and supporting data-driven decisions through autonomous workflows.

The goal is to combine LLM-powered reasoning, external information sources, and structured processing to turn user requests into useful research results.

## Current Focus

The project currently explores:

- Research planning and task orchestration.
- Parallel research execution using LangGraph.
- External information retrieval.
- Evidence collection, classification, and relevance evaluation.
- Research aggregation and opportunity assessment.
- Report generation.
- Persistent workflow state and conversation history.

## Tech Stack

### Backend and Agent
- Python
- FastAPI
- LangGraph
- PostgreSQL
- Tavily
- Ollama

### Frontend
- React
- TypeScript
- Vite

## Project Structure

```text
data-agent/
├── agent/       # Agent and research workflows
├── backend/     # API and backend services
├── frontend/    # Web application
├── resources/   # Project resources
└── README.md
```

## Development Status

The project is currently in an experimental development stage.

Current work focuses on improving research quality, evidence relevance, workflow orchestration, and the integration between the agent and backend.

## Goals

- Improve research accuracy and source relevance.
- Build reliable multi-step agent workflows.
- Support structured research and evidence-based analysis.
- Integrate the agent with a user-facing application.
- Improve persistence, error handling, and observability.

---

*Built as a learning and development project.*