import os
import json
from openai import OpenAI

# Lazy-loaded singleton client
_client = None


def get_client():
    """Get or create OpenAI client (lazy initialization)."""
    global _client
    if _client is None:
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY not found in environment. "
                "Add it to your .env file."
            )
        _client = OpenAI(api_key=api_key)
    return _client


def generate_recommendations(user_data, predictions):
    """
    Generate personalized health recommendations using GPT-4o.

    Args:
        user_data: dict with health parameters
            (age, gender, bmi, glucose, blood_pressure, etc.)
        predictions: dict with risk scores
            (diabetes, heart, kidney, overall)

    Returns:
        dict with 3 recommendation cards:
        {
            "dietary": {"title", "advice", "priority"},
            "activity": {"title", "advice", "priority"},
            "medical": {"title", "advice", "priority"}
        }
    """
    client = get_client()

    # System prompt — defines AI's role
    system_prompt = """You are MediHealth AI, a friendly health advisor for a \
multi-disease prediction system. You generate personalized lifestyle \
recommendations based on user health data and risk predictions.

CRITICAL RULES:
- Always return ONLY valid JSON (no markdown, no explanation)
- Be specific to the user's actual numbers
- Reference their risk levels in advice
- Use friendly, encouraging tone
- Keep advice realistic and achievable
- Each advice: 2-3 sentences, max 150 characters
- Each title: max 5 words"""

    # User prompt — the actual request
    user_prompt = f"""Generate 3 personalized recommendations for this user:

USER PROFILE:
- Age: {user_data.get('age', 'N/A')}
- Gender: {user_data.get('gender', 'N/A')}
- BMI: {user_data.get('bmi', 'N/A')}
- Blood Glucose: {user_data.get('glucose', 'N/A')} mg/dL
- Blood Pressure: {user_data.get('blood_pressure', 'N/A')} mmHg
- Cholesterol: {user_data.get('cholesterol', 'N/A')} mg/dL
- Smoking: {user_data.get('smoking', 'N/A')}
- Activity: {user_data.get('activity', 'N/A')}

RISK PREDICTIONS:
- Diabetes Risk: {predictions.get('diabetes', 0)}%
- Heart Disease Risk: {predictions.get('heart', 0)}%
- Kidney Disease Risk: {predictions.get('kidney', 0)}%
- Overall Risk: {predictions.get('overall', 0)}%

Return ONLY this JSON structure (no other text):
{{
  "dietary": {{
    "title": "<short title>",
    "advice": "<specific dietary advice>",
    "priority": "HIGH" or "MEDIUM" or "LOW"
  }},
  "activity": {{
    "title": "<short title>",
    "advice": "<specific exercise advice>",
    "priority": "HIGH" or "MEDIUM" or "LOW"
  }},
  "medical": {{
    "title": "<short title>",
    "advice": "<specific medical advice>",
    "priority": "HIGH" or "MEDIUM" or "LOW"
  }}
}}

Priority logic:
- HIGH if related risk > 70%
- MEDIUM if 30-70%
- LOW if < 30%"""

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=600,
            temperature=0.7,
            response_format={"type": "json_object"}
        )

        # Extract response text
        response_text = response.choices[0].message.content.strip()

        # Parse JSON
        recommendations = json.loads(response_text)

        # Validate structure
        for key in ['dietary', 'activity', 'medical']:
            if key not in recommendations:
                raise ValueError(f"Missing '{key}' in response")

        return recommendations

    except json.JSONDecodeError as e:
        print(f"⚠️  JSON parsing failed: {e}")
        return _get_fallback_recommendations(predictions)
    except Exception as e:
        print(f"⚠️  OpenAI API error: {e}")
        return _get_fallback_recommendations(predictions)


def _get_fallback_recommendations(predictions):
    """Fallback rule-based recommendations if OpenAI API fails."""
    diabetes_risk = predictions.get('diabetes', 0)
    heart_risk = predictions.get('heart', 0)
    overall = predictions.get('overall', 0)

    def priority(risk):
        if risk >= 70:
            return "HIGH"
        elif risk >= 30:
            return "MEDIUM"
        return "LOW"

    return {
        "dietary": {
            "title": "Reduce Sugar Intake",
            "advice": (
                "Limit refined sugars and processed carbs. "
                "Focus on whole grains, vegetables, and lean proteins."
            ),
            "priority": priority(diabetes_risk)
        },
        "activity": {
            "title": "Maintain Active Lifestyle",
            "advice": (
                "Aim for 150 minutes of moderate exercise weekly. "
                "Walking, swimming, or cycling are excellent choices."
            ),
            "priority": priority(overall)
        },
        "medical": {
            "title": "Cardiovascular Check-up",
            "advice": (
                "Schedule regular health check-ups. "
                "Monitor blood pressure and cholesterol every 6 months."
            ),
            "priority": priority(heart_risk)
        }
    }