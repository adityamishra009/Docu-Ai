# Docu-AI Frontend

Light-mode React + TypeScript + Vite interface for the Docu-AI FastAPI RAG backend.

## Prerequisites

- Node.js 18+ and npm
- Running Docu-AI FastAPI backend (default: `http://127.0.0.1:8000/api/v1`)

## Setup & Run

```bash
cd Frontend
npm install
cp .env.example .env
npm run dev
```

The app will start at `http://localhost:5173`.

## Build for Production

```bash
npm run build
npm run preview
```

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000/api/v1` | Base URL for FastAPI RAG endpoints |
