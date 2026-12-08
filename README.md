# Foody

Foody is a single-repository monolithic application. The React/Vite frontend and Django/DRF backend live in the same repository while remaining independently runnable during development.

## Project structure

```text
Foody/
├── frontend/              # React + Vite + Tailwind CSS
│   ├── public/
│   └── src/
│       ├── assets/
│       ├── components/
│       ├── pages/
│       ├── layouts/
│       ├── routes/
│       ├── features/
│       ├── services/
│       ├── store/
│       ├── hooks/
│       └── utils/
├── backend/               # Django + Django REST Framework
│   ├── config/
│   ├── apps/
│   │   ├── accounts/
│   │   ├── friendships/
│   │   ├── groups/
│   │   ├── rotations/
│   │   ├── transactions/
│   │   └── common/
│   └── requirements/
└── docs/
```

The project currently contains setup and configuration only. Authentication, friendships, groups, rotations, transactions, and database models are intentionally not implemented yet.

## Frontend setup

Requirements: Node.js and npm.

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

The frontend runs at <http://localhost:5173>. The Vite setup uses Tailwind CSS 4 through `@tailwindcss/vite`; no legacy Tailwind config file is required for this initial setup.

To create a production build:

```powershell
npm run build
```

## Backend setup

Requirements: Python 3.12+ and a running PostgreSQL instance.

Create and activate a virtual environment from the repository root:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements\base.txt
Copy-Item .env.example .env
```

Open `backend/.env` and replace the placeholder database values and development secret with local values. Then start Django:

```powershell
python manage.py check
python manage.py runserver
```

The API server runs at <http://127.0.0.1:8000>. API documentation is available at:

- Swagger UI: <http://127.0.0.1:8000/api/docs/>
- ReDoc: <http://127.0.0.1:8000/api/redoc/>
- OpenAPI schema: <http://127.0.0.1:8000/api/schema/>

After PostgreSQL is configured, run Django's built-in migrations when needed:

```powershell
python manage.py migrate
```

## Installed dependencies

Frontend: React, React DOM, Vite, Tailwind CSS, React Router DOM, Redux Toolkit, React Redux, Axios, and Lucide React.

Backend: Django, Django REST Framework, PostgreSQL driver (`psycopg[binary]`), Django CORS Headers, DRF Simple JWT, drf-spectacular, python-dotenv, and Pillow.

## Development conventions

- JavaScript and JSX are used on the frontend; TypeScript is not included.
- Frontend and backend stay in this one repository and are deployed as one monolithic application boundary.
- Secrets belong in ignored `.env` files; only placeholder `.env.example` files are committed.
- Feature code should be added within the existing app and feature boundaries as the product is implemented.
