"""Type de note Anki « Ukiyomi » : carte minimaliste (mot, sens, phrase rencontrée, kanji).

Recto : le mot en grand et la phrase où il a été rencontré (mot en gras).
Verso : le mot avec furigana, sa prononciation (champ Audio, facultatif), niveau JLPT / fréquence, sens anglais, seconde langue discrète, la phrase
(ou un exemple du dictionnaire à défaut), puis une tuile par kanji avec son sens et ses lectures.
Le premier champ (Word) sert au contrôle des doublons d'Anki.
"""
from __future__ import annotations

MODEL_NAME = "Ukiyomi"
LEGACY_MODEL_NAMES = ("OCR_jpn",)  # nom d'avant Ukiyomi : encore utilisé tant qu'il n'est pas renommé dans Anki
VERSION_MARK = "/* Ukiyomi note type v2 */"  # à incrémenter à chaque changement de FRONT, BACK ou CSS
SECOND_FIELD = "Meaning2"           # sens dans une seconde langue (facultatif : dictionnaire choisi dans les réglages)
LEGACY_SECOND_FIELDS = ("MeaningFR",)  # ancien nom : gardé tel quel dans les collections qui l'ont déjà
FIELDS = ["Word", "Reading", "Furigana", "Meaning", SECOND_FIELD, "Sentence", "Example",
          "Kanji", "JLPT", "Frequency", "Info"]
# prononciation (« [sound:…] ») : champ ajouté seulement quand l'audio est activé, car ajouter un champ à un type de
# note existant oblige Anki à une synchronisation complète (il le fait confirmer)
AUDIO_FIELD = "Audio"
CARD_NAME = "Recognition"

FRONT = """<div class="ukiyomi">
  <div class="word">{{Word}}</div>
  {{#Sentence}}<div class="sentence">{{Sentence}}</div>{{/Sentence}}
</div>"""

BACK = """<div class="ukiyomi">
  <div class="word">{{#Furigana}}{{Furigana}}{{/Furigana}}{{^Furigana}}{{Word}}{{/Furigana}}</div>
  {{#Audio}}<div class="audio">{{Audio}}</div>{{/Audio}}
  <div class="meta">{{#JLPT}}<span class="pill jlpt">{{JLPT}}</span>{{/JLPT}}{{#Frequency}}<span class="pill">{{Frequency}}</span>{{/Frequency}}{{#Info}}<span class="pill info">{{Info}}</span>{{/Info}}</div>
  <div class="meaning">{{Meaning}}</div>
  {{#Meaning2}}<div class="fr">{{Meaning2}}</div>{{/Meaning2}}
  {{#Sentence}}<div class="sentence">{{Sentence}}</div>{{/Sentence}}
  {{^Sentence}}{{#Example}}<div class="example">{{Example}}</div>{{/Example}}{{/Sentence}}
  {{#Kanji}}<div class="kanji">{{Kanji}}</div>{{/Kanji}}
</div>"""

CSS = VERSION_MARK + """
.card {
  font-family: "Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic UI", "Yu Gothic", "Noto Sans JP",
               "Noto Sans CJK JP", "Meiryo", system-ui, sans-serif;
  font-size: 18px; line-height: 1.55; text-align: center;
  color: #22252b; background-color: #fafaf8;
}
.card.nightMode, .nightMode .card, .night_mode .card { color: #e7e7e4; background-color: #1d1e21; }

.ukiyomi { max-width: 34em; margin: 0 auto; padding: 1.6em 1em 2.2em; }
.word { font-size: 3em; font-weight: 500; letter-spacing: .04em; line-height: 1.6; }
.word rt { font-size: .36em; font-weight: 400; letter-spacing: 0; color: #8b9099; }

.audio { margin: -.2em 0 .1em; }
.meta { margin: .1em 0 1.3em; min-height: .5em; }
.pill { display: inline-block; margin: 0 .2em; padding: .12em .7em; border-radius: 999px;
        font-size: .68em; letter-spacing: .02em; color: #5c6270; background: #eceef1; }
.pill.jlpt { color: #6b46c1; background: #efe9fb; }
.pill.info { color: #1f7a6d; background: #e3f4f1; }
.nightMode .pill, .night_mode .pill { color: #b4b9c2; background: #2c2e33; }
.nightMode .pill.jlpt, .night_mode .pill.jlpt { color: #c9b6f5; background: #322a45; }
.nightMode .pill.info, .night_mode .pill.info { color: #8fd6cb; background: #1f3532; }

.meaning { display: inline-block; max-width: 100%; text-align: left; font-size: 1.12em; }
.meaning ol { margin: 0; padding-left: 1.4em; }
.meaning li { margin: .15em 0; }
.meaning li::marker { color: #9aa0a9; }
.fr { margin-top: .55em; font-size: .8em; color: #8b9099; }

.sentence { margin-top: 1.6em; font-size: 1.15em; line-height: 1.8; color: #3d424b; }
.sentence b, .example .kw { font-weight: 600; color: #2f6fde; }
.example { margin-top: 1.6em; }
.ex-jp { font-size: 1.05em; color: #3d424b; }
.ex-en { margin-top: .2em; font-size: .78em; color: #8b9099; }
.nightMode .sentence, .night_mode .sentence, .nightMode .ex-jp, .night_mode .ex-jp { color: #cfd1d4; }
.nightMode .sentence b, .night_mode .sentence b, .nightMode .example .kw, .night_mode .example .kw { color: #7aa7ff; }

.kanji { margin-top: 1.9em; display: flex; flex-wrap: wrap; justify-content: center; gap: .6em; }
.k { flex: 1 1 6em; max-width: 8.5em; padding: .5em .55em .65em; border-radius: .75em; background: #f0f1f3; }
.nightMode .k, .night_mode .k { background: #26282c; }
.kc { font-size: 1.9em; line-height: 1.25; }
.km { font-size: .8em; line-height: 1.35; color: #3d424b; }
.nightMode .km, .night_mode .km { color: #cfd1d4; }
.kr { margin-top: .2em; font-size: .66em; color: #8b9099; }
"""


def model_name(names) -> str:
    """Nom du type de note dans cette collection : « Ukiyomi », ou son ancien nom (« OCR_jpn ») tant qu'il n'a
    pas été renommé dans Anki. Renommer un type de note ne change ni ses notes ni leur planning."""
    names = list(names or [])
    if MODEL_NAME in names:
        return MODEL_NAME
    return next((n for n in LEGACY_MODEL_NAMES if n in names), MODEL_NAME)


def second_field(have) -> str:
    """Nom du champ de la seconde langue dans ce type de note : « Meaning2 », ou l'ancien « MeaningFR ».
    Renommer un champ oblige Anki à une synchronisation complète : on ne le fait jamais à la place de l'utilisateur."""
    have = list(have or [])
    if SECOND_FIELD in have:
        return SECOND_FIELD
    return next((f for f in LEGACY_SECOND_FIELDS if f in have), SECOND_FIELD)


def back_template(second: str = SECOND_FIELD, audio: bool = True) -> str:
    """Verso du type de note : avec le nom de son champ de seconde langue, et sans la ligne de l'audio si le type de
    note n'a pas (encore) de champ Audio (Anki refuse un modèle qui nomme un champ absent)."""
    back = BACK.replace(SECOND_FIELD, second)
    if not audio:
        back = "\n".join(line for line in back.splitlines() if "{{Audio}}" not in line)
    return back


def create_params(name: str = MODEL_NAME, audio: bool = False) -> dict:
    return {"modelName": name, "inOrderFields": FIELDS + ([AUDIO_FIELD] if audio else []), "css": CSS,
            "isCloze": False, "cardTemplates": [{"Name": CARD_NAME, "Front": FRONT, "Back": back_template(audio=audio)}]}


def ensure_model(anki, name: str = "", audio: bool = False, before_audio_field=None) -> str:
    """Crée le type de note s'il manque ; le met à jour si sa version a changé (sans toucher aux notes).
    `name` : nom déjà trouvé avec model_name() (sinon cherché ici). Renvoie « created », « updated » ou « ok ».
    `audio` : le type de note doit avoir le champ Audio. L'ajouter à un type de note existant est un changement de
    structure : Anki peut demander de le confirmer (synchronisation complète ensuite). `before_audio_field()` est
    appelé juste avant, pour le dire à l'utilisateur ; Anki a alors deux minutes pour répondre. Un refus laisse le
    type de note tel quel (AnkiError) : les cartes s'ajoutent sans audio."""
    names = anki.invoke("modelNames") or []
    name = name or model_name(names)
    if name not in names:
        anki.invoke("createModel", **create_params(name, audio))
        return "created"
    have = anki.invoke("modelFieldNames", modelName=name) or []
    second = second_field(have)
    for i, f in enumerate(FIELDS):
        if f not in have and not (f == SECOND_FIELD and second != SECOND_FIELD):
            anki.invoke("modelFieldAdd", modelName=name, fieldName=f, index=i)
    added_audio = False
    if audio and AUDIO_FIELD not in have:
        if before_audio_field is not None:
            before_audio_field()
        slow = getattr(anki, "invoke_slow", None)
        params = dict(modelName=name, fieldName=AUDIO_FIELD, index=len(have))
        slow("modelFieldAdd", AUDIO_FIELD_WAIT_S, **params) if slow else anki.invoke("modelFieldAdd", **params)
        added_audio = True
    css = (anki.invoke("modelStyling", modelName=name) or {}).get("css", "")
    if css.splitlines()[:1] != [VERSION_MARK] or added_audio:
        has_audio = added_audio or AUDIO_FIELD in have
        anki.invoke("updateModelStyling", model={"name": name, "css": CSS})
        anki.invoke("updateModelTemplates", model={"name": name,
                                                   "templates": {CARD_NAME: {"Front": FRONT,
                                                                             "Back": back_template(second, has_audio)}}})
        return "updated"
    return "ok"


AUDIO_FIELD_WAIT_S = 120.0   # le temps de répondre à la question d'Anki (synchronisation complète)
