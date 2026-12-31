<p align="center"><img src="assets/banner.png" alt="SwipeReel" width="100%"></p>

**SwipeReel** genera di continuo video verticali da 10 secondi, divertenti, con la **tua faccia**. Un agente AI inventa le gag, LTX le trasforma in video, e tu li giudichi dal telefono con uno **swipe** come su Tinder. Ogni volta che giudichi puoi dire **perché** (toccando un motivo, scrivendo o con un vocale): l'agente impara e migliora.

Tutto gira in locale sul tuo PC. Nessun servizio a pagamento, nessun dato esce da casa tua.

## Come funziona

```
  Qwen (Ollama) ──idea──▶ LTX 2.5 (ComfyUI) ──video──▶ coda ──▶ 📱 swipe
       ▲                                                          │
       └────────── gusti + motivi (testo / vocale) ◀──────────────┘
```

- **Ciclo infinito** con un interruttore (dal PC o dal telefono). Spento = si ferma subito e libera la GPU.
- **Swipe**: destra 👍 = salvato nei preferiti, sinistra 👎 = cancellato. Dopo ogni swipe compare il pannello del motivo (facoltativo).
- **Scroll infinito**: scorri verso l'alto per passare oltre senza giudicare; i video non giudicati ritornano in un giro continuo, come su TikTok.
- **🧠 Thinking**: cosa pensa e cosa fa l'agente in diretta (fase attuale, idea con il suo «perché» in prima persona, scene scritte per LTX, profilo dei tuoi gusti, errori). Tocca una scheda per leggerla tutta.
- **❤️ Galleria dei preferiti**: i video salvati in una griglia con le miniature; tocca per guardarli, salvarli nella galleria del telefono o farli modificare dall'AI.
- **Bozze e HD**: ogni video nasce come bozza (veloce). Subito dopo viene portato in alta qualità (1080p, Nomos2 4x), prima di generarne un altro, così è già pronto da condividere.
- **Durata variabile**: di base 10 secondi (2 clip da 5 s). Se l'idea è complicata, o la proposta chiede un video più lungo, l'agente sceglie 15 o 20 secondi (3 o 4 clip in catena). Più lungo significa più tempo di generazione e di HD.
- **Regole dell'agente**: sei un ragazzo (niente look o trend femminili come base delle idee, salvo richiesta esplicita tua); vestiti sempre coperti e non rivelanti; esplosioni cinematografiche; audio semplice con un ritmo chiaro; proposte vaghe = una sola gag concreta e veloce sul tema esatto; il video parte con un busto nel colore del vestito e il primo quarto di secondo viene tagliato. Niente video su persone reali legate a reati gravi (la proposta viene segnata come non eseguita).
- **Foto assurde**: ogni tanto, al posto del video, una foto folle (una mucca in ufficio, un rinoceronte volante) generata con Z-Image. Si giudicano nello stesso swipe; la quota si regola con `photo_share`. Se una proposta parla di «foto» o «immagini» (e non di «video»), o se l'idea lo richiede, la foto è **con la tua faccia** incollata su uno sfondo assurdo (es. un razzo sulla luna).
- **Schede trend, balli e musica**: l'agente le elenca e ti chiede «ti piace?» nello stesso swipe. Per le schede musicali l'anteprima suona la **canzone vera** (dalla libreria o scaricata da YouTube, cache in `data/previews`; se non disponibile ripiega su un ritmo sintetizzato con genere e tempo). Le risposte guidano le idee. Se non rispondi, le schede scadono dopo 2 ore e l'agente va avanti da solo. Tra le schede mette **canzoni vere** di tendenza: phonk, funk, slowed/sped-up, hit del momento e canzoni di Natale in stagione (classifiche Spotify pubbliche via kworb + tracklist dei mix virali su YouTube, più SearXNG se configurato).
- **🔎 Ricerca automatica dei trend citati**: se nella proposta scrivi «trend X», «meme Y», «challenge Z», «il trend...», «cerca cos'è...» e hai configurato un'istanza **SearXNG** nel pannello (Impostazioni → «Ricerca web automatica»), l'agente la interroga e include i risultati nel contesto prima di inventare il video.
- **🎵 Canzoni vere nei video**: l'agente sceglie una canzone vera per il video (dalla **libreria** `data/music`, oppure la scarica cercandola su YouTube con yt-dlp quando la chiedi tu, es. «con LUNATIC slowed» o «con Jingle Bell Rock»). In post-produzione l'audio generato viene sostituito con la canzone, con dissolvenza; vale anche per i montaggi di un video esistente («metti la canzone X»). La libreria si gestisce dal pannello PC (carica file o cerca per nome). Spotify non si può scaricare (DRM): la ricerca usa YouTube.
- **✍️ Testo meme vero**: per ogni video o foto l'agente decide un breve testo meme in italiano e il PC lo scrive davvero nel video con ffmpeg (lettere bianche, bordo nero, in alto o in basso): non è l'AI video a disegnarlo.
- **📋 Piano completo per ogni video**: ogni video nasce con un piano salvato (durata, timeline scena per scena, testo meme, canzone e punto di partenza, passi di post-produzione); lo leggi in Thinking alla scheda «Piano completo del video».
- **Proposte generali o precise**: il campo «Proponi un video all'AI» serve sia per un video preciso sia per dire che tipo di video vuoi («voglio più video con canzoni phonk», «usa canzoni di natale», «video più lunghi»): in quel caso l'indicazione finisce nelle istruzioni dell'agente e vale per tutti i video futuri.
- **🔔 Squillo**: un servizio in background ti fa suonare il telefono (suoneria ripetuta fino a 1 minuto) quando c'è una domanda nuova, anche con l'app chiusa; per i video nuovi c'è una notifica normale. Serve essere sulla stessa rete del PC.
- **🗑 Elimina dai preferiti**: scegli le miniature da eliminare, oppure «Vecchi…» (oltre 7 o 30 giorni, tutti tranne gli ultimi 10). L'agente ricorda comunque che ti erano piaciuti.
- **🚩 Report**: tocca la bandierina in alto, scrivi o racconta cosa non va. Il video che stai guardando viene tolto dal feed e cancellato, e la segnalazione compare nel pannello PC ("Segnalazioni dal telefono"). Se stai guardando un video scegli se la segnalazione riguarda **quel video** (viene tolto) oppure **altro** (l'app in generale: il video resta).
- **Ambienti e vestiti sempre diversi**: la tua testa viene ritagliata dal muro della foto e messa sopra l'ambiente della gag (generato con Z-Image); i vestiti li sceglie la gag, non la foto. Serve una foto con sfondo uniforme; se il ritaglio non è affidabile si usa la foto originale.
- **Il tuo volto**: la foto viene descritta da un modello di visione (capelli, vestiti, sfondo) e l'agente scrive scene in primo piano, con il viso sempre visibile.
- **Proposte** 💡: scrivi o racconta un video che vuoi. Passa davanti alle idee dell'agente.
- **Montaggio**: allega un video (o scegline uno tra i preferiti) e scrivi cosa cambiare. Taglio, velocità, titolo, dissolvenze e voce narrante con ffmpeg; cambio di stile o contenuto con LTX video-to-video.
- **Trend**: scrivi nel pannello i balletti e i suoni del momento, incolla link TikTok nelle proposte (si leggono solo i metadati pubblici) o collega una tua istanza SearXNG per la ricerca automatica.
- **👥 Persone secondarie (opzionali)**: nel pannello puoi aggiungere un cane, amici o altri partecipanti (nome, descrizione e foto facoltativa). L'agente può metterli in alcuni video o foto quando servono alla gag, ma non devono apparire per forza: il protagonista resti tu.
- **📊 Dashboard PC sul telefono**: ingranaggio ⚙️ in alto → «Dashboard del PC»: la stessa dashboard del PC (foto, persone secondarie, trend, canzoni, proposte, registro) dentro l'app, con caricamento di foto e file.
- **📡 Scelta del server al primo avvio**: l'app cerca da sola i server SwipeReel sulla stessa rete (UDP broadcast, porta 8788), te li elenca e ti fa scegliere a quale collegarti; in alternativa inserisci indirizzo e codice a mano o scansioni il QR. Non si collega più da sola senza scelta.
- **Pannello PC** su `http://localhost:8787`: foto del viso, persone secondarie, interruttore, stato, impostazioni, QR per collegare il telefono, cosa ha imparato l'agente.

## Client PC (Linux e Windows)

Lo swipe anche dal computer: video, voti con il motivo, schede trend, proposte, segnalazioni, preferiti, timer e condividi (📤 il PC pubblica da solo su YouTube, Instagram o TikTok, vedi sotto). Scarica il file dalle [release](https://github.com/ALEXLIONBIT/swipereel/releases):

- **Windows:** `SwipeReel-windows-x64.exe`, doppio clic. Non è firmato: se Windows lo blocca, «Ulteriori informazioni» → «Esegui comunque».
- **Linux:** `SwipeReel-linux-x64.tar.gz`, estrai ed esegui `./swipereel/install-linux.sh`.

Il programma trova il PC con SwipeReel sulla rete (o usa `SwipeReel indirizzo:porta`; `--reset` lo dimentica) e apre la pagina `http://PC:8787/client`. Se ci sono più browser chiede prima quale usare (oppure `--browser=firefox`): Edge, Chrome, Chromium e Brave aprono una finestra senza barra degli indirizzi, Firefox una finestra normale. La prima volta da un altro PC chiede il codice della Dashboard. Comandi: → mi piace, ← non mi piace, ↓ ↑ scorri, spazio pausa. Per compilarlo: `client/build.sh` (.NET SDK 10).

**⏰ Timer:** in Impostazioni (app) o con ⏰ (client) scegli a che ora l'agente si accende e si spegne.

## Requisiti

| Cosa | Note |
|---|---|
| PC Linux con GPU NVIDIA | testato su RTX 5070 12 GB |
| [Ollama](https://ollama.com) + un modello Qwen grande | di default `coffeemeist3r/qwen4-35b-iq2xxs`, cambiabile dal pannello (anche con file `.gguf` per llama.cpp) |
| ComfyUI + LTX 2.5 con gli script `long_video.py` / `ltx_gen.py` | **non inclusi in questo repository**: percorso con `LTX_TOOLS` (default `~/ltx-tools`) e Python di ComfyUI con `COMFY_PY` (default `~/comfyui-venv/bin/python`) |
| ffmpeg, Python 3.10+ | `yt-dlp` facoltativo (link TikTok nelle proposte) |
| Android 11+ | per l'app; per compilarla servono Android SDK e JDK 17/21 |

## Accessi e pubblicazione automatica

Con 🔑 **Accessi** (client PC e app) entri una volta in TikTok, YouTube e Instagram dentro un Chrome che gira sul PC su uno schermo virtuale. In ⚙️ **Impostazioni** scegli su quali social pubblica il tasto 📤 al centro (la scelta vale per telefono e web): un tocco, 5 secondi per annullare, e il PC pubblica il video **visibile a tutti**, con l'etichetta «creato con l'IA» dove il sito la offre e `#AI` nel testo.

```bash
./install-social.sh        # servizio a parte sulla porta 8789 (servono Google Chrome e Xvfb)
```

- Le foto su YouTube escono come **Post** del canale, i video come Shorts. Sul telefono, tenendo premuto 📤 scegli il social al volo.
- Anche dai preferiti: tocca una foto o un video e scegli 📤 Condividi.
- La password la scrivi tu nella finestra del sito: SwipeReel non la salva. Resta la sessione, in `data/browser` (fuori da git). Trattala come una password.
- La pagina si apre solo dal PC stesso o via Tailscale, mai dalla rete locale in chiaro.
- Su YouTube aspetta che finiscano i controlli prima di pubblicare, e se trovano un problema chiede a te.
- CAPTCHA, verifiche e pagine cambiate non vengono aggirati: la pubblicazione si ferma con ✋ e la finisci tu da «Apri la finestra».
- I siti possono limitare gli account che pubblicano con strumenti automatici: usalo con moderazione.
- Prova senza pubblicare: `SOCIAL_DRY_RUN=1 ./run-social.sh`.

## SwipeTube: un film a notte

🎬 (in alto, sul telefono e sul client PC) apre i film orizzontali lunghi, circa 10 minuti in 1920x1080. Ogni film ha copertina, titolo, descrizione ed elenco delle scene; mentre è in lavorazione si vede l'avanzamento. Sul PC puoi anche scaricarlo ed eliminarlo, sul telefono si guarda a tutto schermo in orizzontale.

In ⚙️ Impostazioni: **crea un film ogni notte** (di base acceso) e l'ora di inizio (01:00, orario del PC). La generazione tiene occupata la scheda video per ore (circa 11 su una RTX 5070 da 12 GB): mentre gira, l'agente dei video brevi resta in pausa.

Per il film di ogni notte lancia una volta `./install-tube.sh`. Servono gli strumenti locali in `~/ltx-tools` (Z-Image, MiniMax H3, upscaling), Muse su Magnitude per la storia e una voce salvata in CastVoice per il narratore (Qwen3-TTS, in locale). I personaggi stanno in `data/tube/cast.json`, che non va su GitHub. Un film a mano: `python3 server/tube.py film <nome> --theme "..."`; se si interrompe, riprende da dove era.

La sezione gira nel servizio sulla porta 8789, quindi serve `./install-social.sh` (e Tailscale per guardare da telefono o da un altro PC). Il generatore scrive una cartella per film, `data/tube/<id>/`, con `meta.json`, `film.mp4` e `cover.jpg`; le cartelle senza `meta.json` non compaiono. Le due impostazioni stanno nella tabella `prefs` di `data/social.db` (`tube_night`, `tube_hour`, valori in JSON; se la riga manca vale il valore di base).

## Copia da TikTok

📋 apre TikTok: scorri normalmente e premi **Copia questo video**. Il PC lo scarica (se si può), lo guarda e lascia all'agente una proposta: stessa scena e stesse azioni, con il cane protagonista. Quando è pronto compare in home.

- **Web e telefono**: TikTok gira nel browser virtuale del PC, con l'accesso fatto da 🔑. Immagini e audio arrivano in diretta dove stai guardando (servono `pactl` e `parec`).
- **App TikTok**: tieni premuto 📋 sul telefono per usare quella vera, poi Condividi → SwipeReel.
- Per copiare un file: ⚙️ Impostazioni → 📋 Copia un video.

## Installazione

```bash
git clone <questo repository> swipereel && cd swipereel
./install.sh --service --apk
```

- `./install.sh` controlla i requisiti, crea l'ambiente Python e le cartelle.
- `--service` installa il servizio utente: il server parte da solo a ogni login e gira in background.
- `--apk` compila l'app Android in `SwipeReel.apk`.
- Senza `--service` avvia a mano con `./run.sh`.

Se i percorsi di LTX/ComfyUI sono diversi dai predefiniti, scrivili in `~/.config/swipereel.env` (letto dal servizio):

```
LTX_TOOLS=/percorso/ltx-tools
COMFY_PY=/percorso/comfyui-venv/bin/python
```

## Collegare il telefono

1. Installa `SwipeReel.apk` sul telefono: scaricalo dalla pagina **Releases** del repository oppure compilalo con `./install.sh --apk`. Da PC: `adb install -r SwipeReel.apk`.
2. Apri `http://localhost:8787` sul PC: lì vedi indirizzo, codice e QR.
3. Nell'app scegli il tuo PC tra i server trovati sulla rete (oppure inserisci indirizzo e codice a mano, o scansiona il QR con la fotocamera: si apre l'app già collegata).
4. Carica almeno una tua foto frontale nel pannello e accendi l'**Agente**.

PC e telefono devono stare sulla stessa rete (Wi-Fi o VPN come Tailscale). Da fuori rete il server richiede sempre il codice di abbinamento.

## Cose da sapere

- **GPU condivisa**: Qwen e LTX non entrano insieme in 12 GB. Il ciclo li alterna: mentre genera, la GPU non è libera per altro. Spegni l'interruttore per riaverla.
- **Tempi**: ogni video richiede alcuni minuti. La coda si ferma a 30 video non giudicati (impostabile) o se lo spazio libero scende sotto 8 GB.
- **Musica**: di base il video ha la musica generata dal modello video; se il piano sceglie una canzone vera la sostituisce con quella originale. Se in una proposta o nelle indicazioni chiedi un titolo o un genere (phonk, funk, natale, trap...), l'agente mette una canzone vera di quel titolo/genere: prima dalla libreria in `data/music/` (pannello PC), altrimenti la scarica con yt-dlp dalla ricerca YouTube.
- **Faccia**: il video parte da una tua foto come primo fotogramma; la somiglianza può calare nel corso della clip. In MiniMax H3 i primi 0,8-1 s sono un passaggio dal ritaglio piatto al volto generato: vengono tagliati in automatico.
- **Trend TikTok**: TikTok non offre un'API pubblica per i trend, e questo progetto non fa scraping delle sue API interne. Le fonti sono quelle elencate sopra (trend scritti a mano, link TikTok incollati, SearXNG opzionale, classifiche Spotify pubbliche e ricerca YouTube via yt-dlp).
- **Interruttore agente**: verde = acceso, rosso = spento (app e pannello PC).
- **Scarica**: il tasto ⬇ (e «Guarda e salva» nei preferiti) chiede al PC di creare prima la versione HD, con priorità, e poi la scarica e la salva in galleria. Serve l'agente acceso; se l'HD non riesce si può salvare la bozza.
- **Squillo**: le domande dell'agente fanno squillare il telefono solo dalle 8 alle 21 e se il Non disturbare è spento. Altrimenti arrivano come notifiche normali.
- **Swipe**: il gesto si blocca su un asse. Lo scroll verso l'alto è facile e veloce; per votare serve un gesto orizzontale deciso. Scorrendo verso il basso si torna al video precedente (fino a 30 indietro), per rimediare a uno scroll fatto per sbaglio.
- **Posa ed espressione**: l'agente varia posizione, sguardo ed espressione dei video e non usa sempre il sorriso verso la camera; le richieste di ballo possono avere inquadratura più larga.
- **Modalità veloce**: si attiva dalle impostazioni (⚙️); con la modalità attiva like e dislike non chiedono il motivo.
- **Download in background**: Scarica (dalla card o dai preferiti, anche con più video scelti) mette tutto in coda; intanto puoi scorrere. Un badge ⬇ in alto sulla card mostra l'avanzamento e permette di annullare.
- **Fuori casa**: installa Tailscale sul PC e sul telefono (stesso account). L'app impara da sola l'indirizzo Tailscale del PC e, se l'indirizzo di casa non risponde, passa a quello da sola.
- **Durate esatte**: nelle proposte scrivi «7 secondi», «25 sec»... e il video dura quanto chiesto (3-60 s). Coda massima predefinita: 1000 video.
- **Motore video**: MiniMax H3 (locale, in ComfyUI) al posto di LTX uncensored: fino a 15 s in un colpo solo (stessa faccia per tutto il video), audio nativo, prompt scritti secondo per secondo. Si cambia con `engine` (`h3` / `ltx`) nella configurazione.
- **Privacy**: foto, video, voti e vocali stanno in `data/` (ignorata da git). Il codice di abbinamento è in `data/studio.db`.

## Struttura

```
server/        API + pannello web (FastAPI): main.py, worker.py, agent.py, trends.py, music.py, stt.py, store.py
android/       app Android (Java, nessuna dipendenza esterna)
assets/        logo e banner
install.sh     installatore      run.sh / install-service.sh   avvio e servizio
```

## Comandi utili

```bash
./run.sh                                    # avvio manuale
journalctl --user -u ai-tiktok-studio -f    # log del servizio
systemctl --user disable --now ai-tiktok-studio   # ferma e disattiva il servizio
```
