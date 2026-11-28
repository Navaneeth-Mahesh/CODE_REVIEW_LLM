@'
# CodeClarity Deployment

## Architecture

- Frontend: Vercel
- Backend: Render
- Database: Render PostgreSQL
- AI: Gemini API

## Backend deployment

1. Connect the GitHub repository to Render.
2. Use the render.yaml Blueprint configuration.
3. Create a PostgreSQL database on Render.
4. Set DATABASE_URL to the PostgreSQL internal connection URL.
5. Set GEMINI_API_KEY.
6. Set COOKIE_SECURE=true.
7. Set ALLOWED_ORIGINS to the deployed frontend URL.
8. Deploy the backend.

## Frontend deployment

1. Import the GitHub repository into Vercel.
2. Set the Root Directory to frontend.
3. Use Vite as the framework.
4. Build command: npm run build.
5. Output directory: dist.
6. Deploy the frontend.

## Connect frontend and backend

After Render deployment, replace YOUR-RENDER-SERVICE in frontend/vercel.json with the actual Render service hostname.

Set ALLOWED_ORIGINS in Render to the Vercel frontend URL.

Commit and push the updated configuration, then redeploy Vercel.

## Verify

Check the backend health endpoint:

https://YOUR-RENDER-SERVICE.onrender.com/api/health

Expected response:

{"status":"ok"}

Then test frontend registration, login, project upload, AI analysis and logout.
'@ | Set-Content docs/DEPLOY.md -Encoding utf8