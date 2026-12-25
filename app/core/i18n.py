"""Language helper for SOUNDARYA responses (English default, Hindi & Hinglish optional)."""

from __future__ import annotations
from typing import Dict


MESSAGES: Dict[str, Dict[str, str]] = {
    "English": {
        "folder_opened": "Opened the {folder} folder.",
        "folder_failed": "Could not find or open the '{folder}' folder.",
        "memory_saved": "Saved this information to your personal memory.",
        "memory_found": "Found in your personal notes: '{title}' — {content}",
        "memory_doc_found": "Found in document '{filename}': {content}...",
        "memory_not_found": "No records matching '{query}' were found in your notes.",
        "tasks_header": "Here are your pending tasks:\n{items}",
        "tasks_empty": "You have no pending tasks. Your schedule is clear.",
        "task_added": "Added task '{title}' to your schedule.",
        "rag_found": "From document '{filename}':\n{content}",
        "rag_not_found": "No matching context for '{query}' was found in your documents.",
        "emergency_stopped": "Emergency STOP activated. All automation has been halted.",
        "emergency_reset": "Emergency STOP cleared. Device automation is ready.",
        "ai_error": "Sorry, I encountered an error generating a response: {error}",
        "access_denied": "Access denied by security policy.",
    },
    "Hinglish": {
        "folder_opened": "{folder} folder open kar diya hai.",
        "folder_failed": "'{folder}' folder nahi mila ya open nahi ho saka.",
        "memory_saved": "Ye information maine aapki personal memory mein save kar li hai.",
        "memory_found": "Aapke personal notes mein mila: '{title}' — {content}",
        "memory_doc_found": "Document '{filename}' mein mila: {content}...",
        "memory_not_found": "Notes mein '{query}' se related koi record nahi mila.",
        "tasks_header": "Aapka schedule aur pending tasks ye hain:\n{items}",
        "tasks_empty": "Aapke paas filhaal koi pending task nahi hai. Schedule bilkul clear hai.",
        "task_added": "Task '{title}' schedule mein add kar diya gaya hai.",
        "rag_found": "Document '{filename}' ke reference se:\n{content}",
        "rag_not_found": "Aapke personal documents mein '{query}' ke bare mein koi context nahi mila.",
        "emergency_stopped": "Emergency STOP activate ho gaya hai. Saari automation rok di gayi hai.",
        "emergency_reset": "Emergency STOP clear ho gaya hai. Automation phir se ready hai.",
        "ai_error": "Maaf kijiye, mujhe response generate karne mein samasya aayi: {error}",
        "access_denied": "Security policy ke karan access deny kar diya gaya.",
    },
    "Hindi": {
        "folder_opened": "{folder} फ़ोल्डर खोल दिया गया है।",
        "folder_failed": "'{folder}' फ़ोल्डर नहीं मिला या खोला नहीं जा सका।",
        "memory_saved": "यह जानकारी आपकी निजी मेमोरी में सहेज ली गई है।",
        "memory_found": "आपके नोट्स में मिला: '{title}' — {content}",
        "memory_doc_found": "दस्तावेज़ '{filename}' में मिला: {content}...",
        "memory_not_found": "आपके नोट्स में '{query}' से संबंधित कोई रिकॉर्ड नहीं मिला।",
        "tasks_header": "आपके लंबित कार्य यह हैं:\n{items}",
        "tasks_empty": "आपका कोई लंबित कार्य नहीं है।",
        "task_added": "कार्य '{title}' आपकी सूची में जोड़ दिया गया है।",
        "rag_found": "दस्तावेज़ '{filename}' के संदर्भ से:\n{content}",
        "rag_not_found": "आपके दस्तावेज़ों में '{query}' से संबंधित कोई जानकारी नहीं मिली।",
        "emergency_stopped": "आपातकालीन STOP सक्रिय हो गया है। सभी स्वचालन रोक दिए गए हैं।",
        "emergency_reset": "आपातकालीन STOP हटा दिया गया है।",
        "ai_error": "क्षमा करें, उत्तर तैयार करने में त्रुटि हुई: {error}",
        "access_denied": "सुरक्षा नीति द्वारा अनुमति अस्वीकार की गई।",
    },
}


def normalize_language(language: str | None) -> str:
    """Normalize user language setting to English, Hindi, or Hinglish."""
    if not language:
        return "English"
    lang = language.strip().lower()
    if lang == "hindi":
        return "Hindi"
    if lang == "hinglish":
        return "Hinglish"
    return "English"


def get_message(key: str, language: str | None = "English", **kwargs: object) -> str:
    """Format a localized response message with safe fallback to English."""
    lang = normalize_language(language)
    template = MESSAGES.get(lang, MESSAGES["English"]).get(key) or MESSAGES["English"].get(key, key)
    return template.format(**kwargs)
