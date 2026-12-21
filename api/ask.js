// ForgePilot Gemini endpoint (Vercel serverless).
// Author: Aryanmouli Cherupalli. The key lives only in the GEMINI_API_KEY
// environment variable on the Vercel project. Without it, the endpoint
// returns demo mode with no invented answer, and the app says so plainly
// while every local coding tool keeps working.

const MODEL = process.env.GEMINI_MODEL || 'gemini-2.5-flash';

module.exports = async function handler(req, res) {
  if (req.method !== 'POST') {
    res.status(405).json({ error: 'POST only' });
    return;
  }
  const question = (req.body && req.body.question) || '';
  const preferences = (req.body && req.body.preferences) || {};
  const key = (process.env.GEMINI_API_KEY || '').trim();
  if (!key) {
    res.status(200).json({ mode: 'demo', text: null });
    return;
  }
  const prompt =
    'You are ForgePilot, a coding helper assistant built by Aryanmouli ' +
    'Cherupalli. Answer in plain words, never invent facts, and say ' +
    `clearly when you are unsure. User preferences: ${JSON.stringify(preferences)}.\n\nUser: ` +
    question;
  try {
    const response = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'x-goog-api-key': key },
        body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
      }
    );
    if (!response.ok) {
      res.status(200).json({ mode: 'demo', text: null });
      return;
    }
    const payload = await response.json();
    const text = payload.candidates[0].content.parts[0].text;
    res.status(200).json({ mode: 'live', text });
  } catch {
    res.status(200).json({ mode: 'demo', text: null });
  }
};
