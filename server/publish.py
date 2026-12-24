"""Pubblicazione commenti su TikTok / YouTube.

Le funzioni ricevono il token come argomento: lo prendi TU dalle tue credenziali
developer e lo passi (variabile d'ambiente TIKTOK_TOKEN / YOUTUBE_TOKEN, o
inserito nel pannello PC). Questo file NON contiene e NON memorizza credenziali.

Completa qui le chiamate HTTP reali alle API TikTok e YouTube quando hai i token
funzionanti. Al momento sollevano un errore chiaro: nulla si pubblica da solo.
"""
import os


def publish_tiktok(token, video_path, comment):
    """Pubblica un commento su TikTok. Da implementare con la tua API TikTok."""
    if not token:
        raise RuntimeError("TikTok token mancante: imposta TIKTOK_TOKEN")
    # TODO: chiamata reale API TikTok (comment.create o simile) con il tuo token
    raise RuntimeError(
        "Pubblicazione TikTok non implementata: inserisci qui la tua chiamata API con il token che hai generato."
    )


def publish_youtube(token, video_path, comment):
    """Pubblica un commento su YouTube Shorts. Da implementare con la tua API YouTube."""
    if not token:
        raise RuntimeError("YouTube token mancante: imposta YOUTUBE_TOKEN")
    # TODO: chiamata reale API YouTube (commentThreads.insert) con il tuo token
    raise RuntimeError(
        "Pubblicazione YouTube non implementata: inserisci qui la tua chiamata API con il token che hai generato."
    )
