# StatementAnalyser 📊

StatementAnalyser is a 100% free-tier-optimized, full-stack application designed to eliminate the headache of tracking personal finance. Simply drop in a bank or credit card statement (PDF or Scanned Image), and watch it instantly transform into an interactive dashboard breaking down your financial health—without brittle regex or manual entry.

Built using **Angular v20+** (leveraging modern Signals and AI-driven Model Context Protocol tooling) and **Node.js**, powered natively by the **Gemini 2.5 Flash** multimodal engine.

## ✨ Features

- **Multi-Format Ingestion:** Direct binary upload of PDFs or scanned statement images.
- **Zero-OCR Processing:** Uses Gemini’s native multimodal engine to extract text, categories, and totals accurately in a single step.
- **Strict Data Structuring:** Generates guaranteed JSON structure using enforced Gemini Response Schemas.
- **Smart Categorization:** Automatically routes transactions into distinct domains (e.g., *Food, Utilities, Subscriptions, Travel*).
- **Optimization Insights:** Custom AI-generated flags spotting recurring subscriptions, hidden fees, or actionable areas to cut back.
- **Modern Angular Dashboard:** Built on the latest Angular framework patterns, featuring reactive Signals and beautiful data visualizations.

---

## 🛠️ The Free-Tier Architecture

This project is intentionally designed to incur **$0.00** in hosting and infrastructure costs for independent or hobby deployment:

| Layer | Technology | Free Provision |
| :--- | :--- | :--- |
| **Frontend** | Angular v20+ / Tailwind CSS | Hosted on **Vercel** / **Netlify** (Generous free static bandwith) |
| **Backend** | Node.js (Express / Fastify) | Hosted on **Render** (Free Web Service instances) |
| **Parsing Engine** | Gemini 2.5 Flash API | **Google AI Studio** (15 Requests/Min, 1,500 Requests/Day) |
| **Database** *(Optional)* | Supabase | 500MB Postgre SQL database & Auth |

---

## 🚀 Getting Started

### 📦 Prerequisites
- **Node.js** (v18.x or higher)
- **Angular CLI** (`npm install -g @angular/cli`)
- A free **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/)

---

### 🔧 1. Backend Setup (Node.js)

1. Navigate to your backend directory (or initialize a separate repository):
   ```bash
   cd backend
   npm install
