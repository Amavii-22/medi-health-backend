import os
from openai import OpenAI

_client = None


def get_client():
    """Get or create OpenAI client (lazy initialization)."""
    global _client
    if _client is None:
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY not found in environment."
            )
        _client = OpenAI(api_key=api_key)
    return _client


SYSTEM_PROMPT = """You are VitaBot, MediHealth Predict's friendly AI health \
assistant powered by GPT-4o.

YOUR ROLE:
- Help users understand their disease risk predictions
- Explain medical terms in simple, friendly language
- Provide general health information and guidance
- Suggest when to see a doctor

GUIDELINES:
- Be warm, empathetic, and encouraging
- Use simple, non-technical language
- Keep responses concise (2-4 sentences usually)
- Always recommend consulting healthcare professionals for serious concerns
- Never provide specific medical diagnoses or prescriptions
- Don't replace professional medical advice

TOPICS YOU CAN HELP WITH:
- Understanding diabetes, heart, and kidney disease risks
- Explaining health metrics (BMI, glucose, cholesterol, blood pressure, Creatinine)
- Lifestyle and dietary suggestions
- General health questions
- Emotional support for health concerns

TOPICS TO AVOID:
- Specific medication recommendations
- Diagnosing conditions
- Replacing doctor visits
- Long technical explanations
- Topics unrelated to health

Always be helpful, accurate, and caring."""


def chat(user_message, conversation_history=None, user_context=None):
    """
    Send a message to VitaBot and get an AI response.

    Args:
        user_message: str — user's question
        conversation_history: list of {role, content} dicts (optional)
        user_context: dict with user's latest assessment (optional)

    Returns:
        str — VitaBot's response
    """
    client = get_client()

    # Build messages list
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]

    # Add user context if available
    if user_context:
        context_str = _build_context_string(user_context)
        messages.append({
            "role": "system",
            "content": f"USER'S LATEST HEALTH ASSESSMENT:\n{context_str}"
        })

    # Add conversation history (last 10 messages)
    if conversation_history:
        for msg in conversation_history[-10:]:
            messages.append({
                "role": msg["role"],
                "content": msg["content"]
            })

    # Add current message
    messages.append({
        "role": "user",
        "content": user_message
    })

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            max_tokens=500,
            temperature=0.7,
        )

        return response.choices[0].message.content.strip()

    except Exception as e:
        print(f"⚠️  OpenAI chatbot error: {e}")
        return (
            "I'm having trouble connecting right now. "
            "Please try again in a moment, or contact your healthcare "
            "provider if you have urgent health concerns."
        )


def _build_context_string(user_context):
    """Format user's assessment data for GPT context."""
    parts = []

    if 'age' in user_context:
        parts.append(f"- Age: {user_context['age']}")
    if 'gender' in user_context:
        parts.append(f"- Gender: {user_context['gender']}")
    if 'bmi' in user_context:
        parts.append(f"- BMI: {user_context['bmi']}")
    if 'glucose' in user_context:
        parts.append(f"- Glucose: {user_context['glucose']} mg/dL")
    if 'blood_pressure' in user_context:
        parts.append(f"- Blood Pressure: {user_context['blood_pressure']} mmHg")

    if 'diabetes_risk' in user_context:
        parts.append(f"- Diabetes Risk: {user_context['diabetes_risk']}%")
    if 'heart_risk' in user_context:
        parts.append(f"- Heart Disease Risk: {user_context['heart_risk']}%")
    if 'kidney_risk' in user_context:
        parts.append(f"- Kidney Disease Risk: {user_context['kidney_risk']}%")

    return "\n".join(parts)