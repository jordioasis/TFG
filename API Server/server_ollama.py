import json
import random
import re
import time
from pathlib import Path
import ollama
from pydantic import BaseModel, Field

#MODEL_NAME = "qwen2.5:3b"
MODEL_NAME = "gemma2:2b"

# ==========================================
# 1. OBJECTES FIXOS DEL JOC
# ==========================================

OBJECTES_FIXOS = [
    {
        "id": "OBJ-01",
        "nom": "Ulleres UV",
        "descripcio": "Permeten llegir missatges escrits amb tinta invisible."
    },
    {
        "id": "OBJ-02",
        "nom": "Lupa de Detectiu",
        "descripcio": "Permet examinar empremtes dactilars i detalls fins."
    },
    {
        "id": "OBJ-03",
        "nom": "Decodificador",
        "descripcio": "Traductor de claus i notes encriptades."
    }
]

NOMS_DISPONIBLES = [
    "Marta Soler", "Oriol Puig", "Núria Vidal", "Ferran Costa",
    "Laia Serra", "Pau Ferrer", "Sílvia Martí", "Joan Roca",
    "Berta Casals", "Albert Prat", "Gemma Mas", "Quim Valls",
    "Txell Riera", "Arnau Font", "Mireia Bosch", "Pol Camps"
]


# ==========================================
# 2. MICRO-ESQUEMES PYDANTIC
# ==========================================

class NarrativaMissio(BaseModel):
    titol: str
    descripcio: str

class LlistaCarrecs(BaseModel):
    carrecs: list[str] = Field(min_length=8, max_length=8)

class NarrativaTestimoni(BaseModel):
    text_pista: str

class NarrativaTestimoniAmbObjecte(BaseModel):
    missatge_sense_objecte: str
    text_pista: str


# ==========================================
# 3. NETEJA DE FORMAT I VALIDADOR ESTRICTE
# ==========================================

def netejar_text(text: str) -> str:
    t = text.replace("\n", " ").replace("\r", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(text_pista|text|missatge|resposta|escriptio|descripcio)\s*:\s*", "", t, flags=re.IGNORECASE)
    if len(t) >= 2 and t[0] in ('"', "'") and t[-1] == t[0]:
        t = t[1:-1].strip()
    return t


LEXIC_CARACTERISTIQUES = {
    "barret": [r"\bbarret\w*\b", r"\bgorra\b", r"\bcaputxa\b", r"\bdescobert\w*\b"],
    "ulleres": [r"\buller\w*\b", r"\blent\w*\b", r"\bmontura\b"],
    "bigotis": [r"\bbigot\w*\b"],
    "cicatriu": [r"\bcicatri\w*\b", r"\bmarca\b", r"\btall\b", r"\brostre net\b"],
}

NEGACIONS_CATALA = [
    r"\bno\b", r"\bcap\b", r"\bsense\b", r"\bmai\b",
    r"\btampoc\b", r"\bni\b", r"\bdescobert\w*\b", r"\bnet\w*\b", r"\babsència\b"
]

BROSSA_PROHIBIDA = [
    "{", "}", "**", "escriptio", "detallacio", "nivell",
    "ha d'avisar", "ha d'afirmar", "ha de revelar", "escriu 1 frase",
    "usa la paraula", "the ", "suspect", "glasses", "hat", "mustache", "scar", "testigo", "gafas", "cicatrice"
]


def validar_text_pista_catala(
    text: str,
    tipus: str,
    caracteristica: str | None = None,
    valor_afirmat: bool | None = None,
    lloc: str | None = None,
    id_mentider: str | None = None,
    nom_mentider: str | None = None,
) -> tuple[bool, str]:
    t = text.lower().strip()

    # 1. Control de longitud per al quadre de diàleg de Godot
    if len(t) < 12:
        return False, "Text massa curt."
    if len(text) > 155:
        return False, f"Text massa llarg per al quadre de diàleg ({len(text)} caràcters)."

    # 2. Control anti-JSON, anti-markdown i anti-còpia d'instruccions
    for brossa in BROSSA_PROHIBIDA:
        if brossa in t:
            return False, f"Conté format trencat o instrucció copiada ('{brossa}'): '{text}'"

    # 3. Validació específica per tipus de pista
    if tipus == "pista_caracteristica" and caracteristica is not None:
        patrons_car = LEXIC_CARACTERISTIQUES[caracteristica]
        if not any(re.search(p, t) for p in patrons_car):
            return False, f"No esmenta '{caracteristica}': '{text}'"

        te_negacio = any(re.search(p, t) for p in NEGACIONS_CATALA)

        if valor_afirmat is False and not te_negacio:
            return False, f"Hauria de NEGAR '{caracteristica}': '{text}'"

        if valor_afirmat is True and te_negacio:
            return False, f"Hauria d'AFIRMAR '{caracteristica}': '{text}'"

    elif tipus == "pista_ubicacio" and lloc is not None:
        lloc_low = lloc.lower()
        if not re.search(rf"\b{lloc_low}\b", t):
            return False, f"No apareix el sector '{lloc}': '{text}'"

        altres = [s.lower() for s in ["Nord", "Sud", "Est", "Oest", "Centre"] if s.lower() != lloc_low]
        if any(re.search(rf"\b{altre}\b", t) for altre in altres):
            return False, f"Esmenta més d'un sector: '{text}'"

        # Només rebutja si nega directament aquest sector (ex. "no al sud")
        if re.search(rf"\b(no|mai|tampoc)\b.{{0,15}}\b{lloc_low}\b", t):
            return False, f"Nega el sector '{lloc}': '{text}'"

    elif tipus == "pista_refutacio" and id_mentider is not None:
        num_test = str(int(id_mentider.split("-")[1]))
        nom_mentider_low = nom_mentider.split("(")[0].strip().lower() if nom_mentider else ""
        menciona_id = (
            id_mentider.lower() in t
            or re.search(rf"testimoni\s+0?{num_test}\b", t)
            or (bool(nom_mentider_low) and nom_mentider_low in t)
        )
        menciona_mentida = any(w in t for w in ["menti", "mentida", "fals", "engany", "contrari", "oposat"])
        if not (menciona_id and menciona_mentida):
            return False, f"La refutació no cita clarament {id_mentider} ni que menteix: '{text}'"

    return True, "OK"


# ==========================================
# 4. HELPER DE CRIDES AL MODEL
# ==========================================

SYSTEM_CATALA = (
    "Ets un personatge dins d'un joc de detectius en català. "
    "Parla sempre en primera persona amb frases curtes (màxim 20 paraules), naturals i directes. "
    "No escriguis mai claus JSON, asteriscs ni repeteixis instruccions."
)

def demanar_a_llm(prompt: str, schema_cls: type[BaseModel]) -> BaseModel:
    response = ollama.chat(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SYSTEM_CATALA},
            {"role": "user", "content": prompt},
        ],
        format=schema_cls.model_json_schema(),
        keep_alive="10m",
        options={
            "temperature": 0.4,
            "num_ctx": 2048
        }
    )
    return schema_cls.model_validate_json(response["message"]["content"])


# ==========================================
# 5. MOTOR LÒGIC EN PYTHON
# ==========================================

def construir_esquelet_logic(sospitosos: dict) -> dict:
    culpable_id = random.choice(list(sospitosos.keys()))
    culpable_data = sospitosos[culpable_id]
    atributs_reals = culpable_data["atributs"]
    lloc_ocultacio = random.choice(["Nord", "Sud", "Est", "Oest", "Centre"])

    roles = [
        {"tipus": "pista_caracteristica", "car": "barret"},
        {"tipus": "pista_caracteristica", "car": "ulleres"},
        {"tipus": "pista_caracteristica", "car": "bigotis"},
        {"tipus": "pista_caracteristica", "car": "cicatriu"},
        {"tipus": "pista_ubicacio"},
        {"tipus": "pista_refutacio"},
        {"tipus": "sense_valor"},
        {"tipus": "sense_valor"},
    ]
    random.shuffle(roles)

    indexs_car = [i for i, r in enumerate(roles) if r["tipus"] == "pista_caracteristica"]
    index_mentider = random.choice(indexs_car)
    id_mentider = f"TEST-0{index_mentider + 1}"

    indexs_utils = [
        i for i, r in enumerate(roles)
        if r["tipus"] in ("pista_caracteristica", "pista_ubicacio")
    ]
    indexs_amb_objecte = random.sample(indexs_utils, 3)
    mapa_objectes = {
        idx: f"OBJ-0{n + 1}" for n, idx in enumerate(indexs_amb_objecte)
    }

    return {
        "culpable_id": culpable_id,
        "culpable_nom": culpable_data["nom"],
        "atributs_reals": atributs_reals,
        "lloc_ocultacio": lloc_ocultacio,
        "roles": roles,
        "index_mentider": index_mentider,
        "id_mentider": id_mentider,
        "mapa_objectes": mapa_objectes,
    }


# ==========================================
# 6. ENSAMBLADOR NARRATIU
# ==========================================

def generar_missio(missio_id: str, tematica: str, sospitosos: dict) -> dict:
    print(f"Iniciant generació de {missio_id} amb model: {MODEL_NAME}")
    logica = construir_esquelet_logic(sospitosos)
    noms_objectes = {o["id"]: o["nom"] for o in OBJECTES_FIXOS}

    print("1/3 Redactant títol i introducció...")
    info = demanar_a_llm(
        f"Inventa un títol curt i una descripció de 2 frases en català per a un cas de detectius "
        f"ambientat en: {tematica}. Esmenta que cal interrogar 8 testimonis.",
        NarrativaMissio
    )

    print("2/3 Assignant 8 personatges únics...")
    noms_escollits = random.sample(NOMS_DISPONIBLES, 8)
    try:
        carrecs_res = demanar_a_llm(
            f"Dona 8 oficis o càrrecs diferents (1 o 2 paraules cadascun, en català) "
            f"de persones que treballen o passen per aquest escenari: {tematica}.",
            LlistaCarrecs
        )
        carrecs = [netejar_text(c).capitalize() for c in carrecs_res.carrecs]
    except Exception:
        carrecs = ["Guàrdia", "Tècnica", "Conserge", "Visitant", "Netejadora", "Directora", "Becari", "Periodista"]

    noms_complets = [f"{noms_escollits[i]} ({carrecs[i]})" for i in range(8)]
    nom_testimoni_mentider = noms_complets[logica["index_mentider"]]

    print("3/3 Redactant i verificant els 8 diàlegs...")
    testimonis = []
    index_refutacio = None
    caracteristica_mentida = None
    valor_mentit = None

    for i, rol in enumerate(logica["roles"]):
        test_id = f"TEST-0{i + 1}"
        nom_personatge = noms_complets[i]
        obj_id = logica["mapa_objectes"].get(i)
        tipus = rol["tipus"]

        car = None
        valor_afirmat = None
        lloc = None

        if tipus == "pista_caracteristica":
            car = rol["car"]
            es_mentider = (i == logica["index_mentider"])
            valor_real = logica["atributs_reals"][car]
            valor_afirmat = (not valor_real) if es_mentider else valor_real

            if es_mentider:
                caracteristica_mentida = car
                valor_mentit = valor_afirmat

            objectiu = {
                ("barret", True): "Digues en primera persona que vas veure el sospitós i SÍ que portava barret.",
                ("barret", False): "Digues en primera persona que vas veure el sospitós i NO portava barret.",
                ("ulleres", True): "Digues en primera persona que vas veure el sospitós i SÍ que portava ulleres.",
                ("ulleres", False): "Digues en primera persona que vas veure el sospitós i NO portava ulleres.",
                ("bigotis", True): "Digues en primera persona que vas veure el sospitós i SÍ que tenia bigotis.",
                ("bigotis", False): "Digues en primera persona que vas veure el sospitós i NO tenia bigotis.",
                ("cicatriu", True): "Digues en primera persona que vas veure el sospitós i SÍ que tenia una cicatriu.",
                ("cicatriu", False): "Digues en primera persona que vas veure el sospitós i NO tenia cap cicatriu.",
            }[(car, valor_afirmat)]

            pista_dict = {"caracteristica": car, "valor_afirmat": valor_afirmat}

        elif tipus == "pista_ubicacio":
            lloc = logica["lloc_ocultacio"]
            objectiu = (
                f"Digues en primera persona que les pistes indiquen que el lladre s'amaga al sector {lloc}. "
                f"No esmentis cap altre sector."
            )
            pista_dict = {"lugar": lloc}

        elif tipus == "pista_refutacio":
            index_refutacio = i
            objectiu = (
                f"Avisa al detectiu que el testimoni {logica['id_mentider']} ha mentit "
                f"i que la veritat és el contrari del que ha dit. Escriu '{logica['id_mentider']}'."
            )
            pista_dict = {"testigo_refutado_id": logica["id_mentider"]}

        else:
            objectiu = "Digues un comentari quotidià breu i irrellevant sobre la teva feina o el temps, sense parlar del robatori."
            pista_dict = {}

        res = None
        for intent in range(1, 6):
            if obj_id:
                nom_obj = noms_objectes[obj_id]
                prompt = (
                    f"Ets {nom_personatge} en aquest escenari: {tematica}.\n"
                    f"1. missatge_sense_objecte: Explica en 1 frase molt curta (màxim 15 paraules) que hi ha una pista i necessites '{nom_obj}'.\n"
                    f"2. text_pista: {objectiu}"
                )
                candidat = demanar_a_llm(prompt, NarrativaTestimoniAmbObjecte)
                candidat.missatge_sense_objecte = netejar_text(candidat.missatge_sense_objecte)
            else:
                prompt = (
                    f"Ets {nom_personatge} en aquest escenari: {tematica}.\n"
                    f"text_pista: {objectiu}"
                )
                candidat = demanar_a_llm(prompt, NarrativaTestimoni)

            candidat.text_pista = netejar_text(candidat.text_pista)

            valid, motiu = validar_text_pista_catala(
                text=candidat.text_pista,
                tipus=tipus,
                caracteristica=car,
                valor_afirmat=valor_afirmat,
                lloc=lloc,
                id_mentider=logica["id_mentider"] if tipus == "pista_refutacio" else None,
                nom_mentider=nom_testimoni_mentider if tipus == "pista_refutacio" else None,
            )

            if valid and obj_id:
                if noms_objectes[obj_id].lower() not in candidat.missatge_sense_objecte.lower() or len(candidat.missatge_sense_objecte) > 155:
                    valid = False
                    motiu = "missatge_sense_objecte invàlid o massa llarg"

            if valid:
                res = candidat
                break
            print(f"   [Reintent {intent}/5 en {test_id}] {motiu}")

        if res is None:
            print(f"   [Fallback aplicat en {test_id}]")
            fallback_text = {
                "pista_caracteristica": f"Em vaig fixar bé en l'intrus i et confirmo que {'SÍ que' if valor_afirmat else 'NO'} tenia {car}.",
                "pista_ubicacio": f"Segons el rastre que he trobat, el culpable s'amaga al sector {lloc}.",
                "pista_refutacio": f"No et refiïs del testimoni {logica['id_mentider']} ({nom_testimoni_mentider}): ha mentit i la realitat és el contrari.",
                "sense_valor": "Avui tinc molta feina i no he vist res estrany per aquí."
            }[tipus]
            res = NarrativaTestimoniAmbObjecte(
                missatge_sense_objecte=f"Hi ha un indici amagat. Necessites '{noms_objectes[obj_id]}' per examinar-lo." if obj_id else "",
                text_pista=fallback_text,
            )

        missatge_sense = res.missatge_sense_objecte if obj_id else None
        pista_dict["text"] = res.text_pista

        testimonis.append({
            "id": test_id,
            "nom": nom_personatge,
            "posicio_spawn_id": i + 1,
            "tipus_testimoni": tipus,
            "objecte_requerit_id": obj_id,
            "missatge_sense_objecte": missatge_sense,
            "pista": pista_dict
        })

    verb_mentida = "PORTAVA / TENIA" if valor_mentit else "NO PORTAVA / NO TENIA"
    explicacio = (
        f"{logica['culpable_nom']} s'oculta al sector {logica['lloc_ocultacio']}. "
        f"El testimoni {logica['id_mentider']} ({nom_testimoni_mentider}) mentia "
        f"(afirmava que {verb_mentida} {caracteristica_mentida}), "
        f"com va avisar el testimoni TEST-0{index_refutacio + 1}."
    )

    return {
        "missio": {
            "id": missio_id,
            "titol": netejar_text(info.titol),
            "descripcio": netejar_text(info.descripcio)
        },
        "resolucio": {
            "culpable_id": logica["culpable_id"],
            "lloc_ocultacio": logica["lloc_ocultacio"],
            "explicacio": explicacio
        },
        "objectes_mapa": OBJECTES_FIXOS,
        "testimonis": testimonis
    }


if __name__ == "__main__":
    SOSPITOSOS_JOC = {
        "SOSP-01": {
            "nom": "Marc Vila (L'Ombra)",
            "atributs": {"barret": True, "ulleres": False, "bigotis": True, "cicatriu": False}
        },
        "SOSP-04": {
            "nom": "Clara Pons (La Dama Gris)",
            "atributs": {"barret": False, "ulleres": True, "bigotis": False, "cicatriu": True}
        },
        "SOSP-09": {
            "nom": "Jordi Puig (El Rellotger)",
            "atributs": {"barret": True, "ulleres": True, "bigotis": False, "cicatriu": False}
        },
        "SOSP-12": {
            "nom": "Elena Boix (La Flama)",
            "atributs": {"barret": False, "ulleres": False, "bigotis": False, "cicatriu": False}
        }
    }

    inici = time.perf_counter()
    missio_final = generar_missio(
        missio_id="MIS-10",
        tematica="Un teatre d'òpera històric on ha desaparegut la partitura original",
        sospitosos=SOSPITOSOS_JOC
    )
    temps_total = time.perf_counter() - inici

    ruta = Path("data/missions/missio_10.json")
    ruta.write_text(json.dumps(missio_final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Missió desada correctament a {ruta.resolve()} en {temps_total:.2f} segons.")