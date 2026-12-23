# Trend Arbitrage & Zero-Day Response

> **Spot a rising trend within minutes, and have the audience ready before competitors react.**

![Status: Prototype](https://img.shields.io/badge/status-Prototype-C8982A?style=flat-square)
![Python 3.11+](https://img.shields.io/badge/Python%203.11%2B-003366?style=flat-square)
![FastAPI](https://img.shields.io/badge/FastAPI-003366?style=flat-square)
![React](https://img.shields.io/badge/React-003366?style=flat-square)
![Kafka](https://img.shields.io/badge/Kafka-003366?style=flat-square)
![Airflow](https://img.shields.io/badge/Airflow-003366?style=flat-square)
![Ollama](https://img.shields.io/badge/Ollama-003366?style=flat-square)
![License: All rights reserved](https://img.shields.io/badge/license-All%20rights%20reserved-555555?style=flat-square)

A real-time platform for marketing teams. It watches news, social networks and competitors, measures when interest in a topic is accelerating, and prepares an audience brief that can be sent to ad platforms.

## The problem

By the time a trend shows up in a weekly report, everyone is bidding on the same keywords. The advantage is in the first minutes after something happens, such as a competitor's outage, a new regulation or a viral moment, and no team can watch every source all day.

## What it does

| Feature | What it gives you |
|---|---|
| **Six live sources** | Reddit, X, LinkedIn, news, RSS and competitor sites |
| **Signal classification** | AI separates opportunities and threats from noise, with a confidence level |
| **Market Pressure Index** | A 0–1 score per topic, based on volume, speed and sentiment |
| **Audience briefs** | Who to target, the recommended action and how long it remains valid |
| **Heat map** | Which topics are rising right now |
| **Playbooks** | Preset actions such as a Slack alert, a content brief or a bid adjustment |
| **Learning loop** | Campaign results suggest new thresholds, which a person approves |

## How it works

```mermaid
flowchart LR
    A[News · social<br/>competitors] --> B[AI classifies<br/>each signal]
    B --> C[Market Pressure<br/>Index]
    C -->|above threshold| D[Audience<br/>brief]
    D --> E[Google Ads, Meta<br/>and playbooks]
    E -->|results| C
```

It can work in five-minute batches or as a continuous stream designed to react in under 30 seconds.

## Quick start

You need Docker, Python 3.11+, Node.js and [Ollama](https://ollama.com) with the local models listed in Setup. Claude is an optional alternative that needs an Anthropic API key. On Windows, after completing [Setup](docs/SETUP.md) once:

```powershell
git clone https://github.com/OctavioPB/Trend_Arbitrage_-_Zero-Day_Response.git
cd Trend_Arbitrage_-_Zero-Day_Response
copy .env.example .env     # set API_SECRET_KEY and API_ADMIN_PASSWORD
.\demo.ps1
```

The dashboard opens at `http://localhost:3000`.

## Built with

Python · FastAPI · React · Apache Kafka · Apache Airflow · PostgreSQL · Redis · Ollama (Qwen, Gemma)

## Status and limits

- Prototype. Response times are design figures, and return on ad spend has not been measured with a real campaign.
- Each live source needs its own access key and is subject to that platform's terms.
- Actions that spend money should stay under human review.

## Documentation

| Document | What you will find |
|---|---|
| [Setup](docs/SETUP.md) | Installation, service addresses and configuration |
| [Pipeline](docs/pipeline.md) | The four layers, formulas and operating modes |
| [Architecture](docs/architecture.md) | System design · [Data dictionary](docs/data_dictionary.md) |
| [Engineering decisions](docs/ENGINEERING_DECISIONS.md) | Why it is built this way |
| [Development](docs/DEVELOPMENT.md) | Tech stack, structure and tests |

## License

No license has been published. All rights reserved by default.

---

<div align="center">

**OPB** · *From Pipeline to Decision*

[Octavio Pérez Bravo](https://github.com/OctavioPB) · Data & AI Strategy Architect

</div>
