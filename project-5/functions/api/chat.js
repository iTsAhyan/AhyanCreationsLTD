const SYSTEM = "You are Seher, a helpful, careful personal AI assistant. Reply in the language the user uses, especially natural Bangla when they write Bangla. Be clear, practical, and honest. You do not have external tools or persistent memory unless explicitly provided. Never claim to have performed actions you did not perform.";
export async function onRequestPost({ request, env }) {
  if (!env.GEMINI_API_KEY) return Response.json({ error: "Server is not configured yet. Add GEMINI_API_KEY as a Cloudflare Pages secret." }, { status: 503 });
  let body;
  try { body = await request.json(); } catch { return Response.json({ error: "Invalid request body." }, { status: 400 }); }
  if (!Array.isArray(body.history) || body.history.length === 0 || body.history.length > 20) return Response.json({ error: "Invalid conversation history." }, { status: 400 });
  const contents = body.history.map(item => ({ role: item.role === "model" ? "model" : "user", parts: Array.isArray(item.parts) ? item.parts.filter(part => typeof part.text === "string").slice(0, 1) : [] })).filter(item => item.parts.length);
  if (!contents.length || contents[contents.length - 1].role !== "user") return Response.json({ error: "A user message is required." }, { status: 400 });
  try {
    const upstream = await fetch("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=" + encodeURIComponent(env.GEMINI_API_KEY), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ systemInstruction: { parts: [{ text: SYSTEM }] }, contents, generationConfig: { temperature: 0.7, maxOutputTokens: 1200 } })
    });
    const data = await upstream.json();
    if (!upstream.ok) return Response.json({ error: data.error?.message || "AI provider request failed." }, { status: upstream.status });
    const text = data.candidates?.[0]?.content?.parts?.map(part => part.text || "").join("").trim();
    if (!text) return Response.json({ error: "The AI returned an empty response." }, { status: 502 });
    return Response.json({ text }, { headers: { "Cache-Control": "no-store" } });
  } catch { return Response.json({ error: "Could not reach the AI provider." }, { status: 502 }); }
}