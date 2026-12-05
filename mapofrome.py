import json
import math
import os
import urllib.parse
import urllib.request

import folium
from folium import plugins
import streamlit as st
from streamlit_folium import st_folium

# Configurazione schermo intero
st.set_page_config(layout="wide")

if os.path.exists("banner.png"):
  st.image("banner.png")

st.title("🗺️ Mappa di Roma per NCC")
st.write(
    "Inserisci un **Indirizzo** o un **Hotel** per centrare la mappa, filtra"
    " i punti intorno e avvia la navigazione."
)

FILE_GEOJSON = "punti_roma.geojson"


def distanza_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
  """Calcola la distanza in km tra due coordinate geografiche (Haversine)."""
  raggio_terra_km = 6371.0
  phi1, phi2 = math.radians(lat1), math.radians(lat2)
  dphi = math.radians(lat2 - lat1)
  dlambda = math.radians(lon2 - lon1)
  a = (
      math.sin(dphi / 2) ** 2
      + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
  )
  return 2 * raggio_terra_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@st.cache_data
def carica_geojson(file_path: str, mtime: float) -> list[dict]:
  """Carica tutti i punti validi dal file GeoJSON locale."""
  _ = mtime
  if not os.path.exists(file_path):
    return []
  try:
    with open(file_path, "r", encoding="utf-8") as f:
      data = json.load(f)
  except json.JSONDecodeError as e:
    st.error(f"Errore di sintassi JSON in `{file_path}`: {e}")
    return []

  punti = []
  for feature in data.get("features", []):
    geom = feature.get("geometry", {})
    coords = geom.get("coordinates", [])
    props = feature.get("properties", {})
    if len(coords) >= 2 and "nome" in props and "tipo" in props:
      lon, lat = float(coords[0]), float(coords[1])
      punti.append({
          "nome": str(props["nome"]),
          "tipo": str(props["tipo"]).strip().lower(),
          "coords": [lat, lon],
      })
  return punti


def cerca_hotel_locale(query: str, punti: list[dict]) -> dict | None:
  """Cerca un hotel nel GeoJSON locale corrispondente al testo inserito."""
  q = query.strip().lower()
  if not q:
    return None
  hotel_list = [p for p in punti if p["tipo"] == "hotel"]
  for h in hotel_list:
    if h["nome"].lower() == q:
      return h
  for h in hotel_list:
    if q in h["nome"].lower():
      return h
  return None


def geocodifica_indirizzo(query: str) -> tuple[float, float, str] | None:
  """Risolve un indirizzo tramite Nominatim (OpenStreetMap) senza API key."""
  testo = query.strip()
  if not testo:
    return None
  if "roma" not in testo.lower() and "italy" not in testo.lower():
    testo_ricerca = f"{testo}, Roma, Italia"
  else:
    testo_ricerca = testo

  params = urllib.parse.urlencode(
      {"q": testo_ricerca, "format": "json", "limit": 1}
  )
  url = f"https://nominatim.openstreetmap.org/search?{params}"
  req = urllib.request.Request(
      url,
      headers={"User-Agent": "MappaRomaNCC/1.0 (streamlit-app)"},
  )
  try:
    with urllib.request.urlopen(req, timeout=8) as resp:
      risultati = json.loads(resp.read().decode("utf-8"))
      if risultati:
        lat = float(risultati[0]["lat"])
        lon = float(risultati[0]["lon"])
        display_name = risultati[0].get("display_name", testo)
        return lat, lon, display_name
  except Exception:
    return None
  return None


# --- STATO DELLA SESSIONE ---
if "mappa_centro" not in st.session_state:
  st.session_state["mappa_centro"] = [41.8955, 12.4823]
if "mappa_zoom" not in st.session_state:
  st.session_state["mappa_zoom"] = 15
if "etichetta_centro" not in st.session_state:
  st.session_state["etichetta_centro"] = "Centro Roma"
if "punto_selezionato" not in st.session_state:
  st.session_state["punto_selezionato"] = None

mtime_geojson = os.path.getmtime(FILE_GEOJSON) if os.path.exists(FILE_GEOJSON) else 0.0
tutti_punti = carica_geojson(FILE_GEOJSON, mtime_geojson)

if not os.path.exists(FILE_GEOJSON):
  st.error(
      f"File `{FILE_GEOJSON}` non trovato su GitHub! Controlla che sia nella"
      " cartella principale."
  )

# --- 1. CAMPO INIZIALE: INDIRIZZO O HOTEL ---
lista_hotel = sorted(
    [p["nome"] for p in tutti_punti if p["tipo"] == "hotel"],
    key=str.lower,
)

col_input, col_btn = st.columns([4, 1])
with col_input:
  richiesta_centro = st.text_input(
      "📍 Inserisci un indirizzo o un Hotel per centrare la mappa",
      placeholder="Es. Via del Tritone 95 oppure Hotel de Russie",
  )
with col_btn:
  st.write("")
  st.write("")
  centra_mappa = st.button("🎯 Centra mappa", use_container_width=True)

if lista_hotel:
  hotel_rapido = st.selectbox(
      "Oppure seleziona rapidamente un Hotel dal file JSON:",
      options=[""] + lista_hotel,
      index=0,
  )
else:
  hotel_rapido = ""

if centra_mappa and richiesta_centro.strip():
  hotel_trovato = cerca_hotel_locale(richiesta_centro, tutti_punti)
  if hotel_trovato:
    st.session_state["mappa_centro"] = hotel_trovato["coords"]
    st.session_state["mappa_zoom"] = 16
    st.session_state["etichetta_centro"] = f"Hotel: {hotel_trovato['nome']}"
    st.session_state["punto_selezionato"] = None
    st.rerun()
  else:
    with st.spinner("Ricerca coordinate in corso..."):
      geo = geocodifica_indirizzo(richiesta_centro)
    if geo:
      lat, lon, nome_luogo = geo
      st.session_state["mappa_centro"] = [lat, lon]
      st.session_state["mappa_zoom"] = 16
      st.session_state["etichetta_centro"] = nome_luogo
      st.session_state["punto_selezionato"] = None
      st.rerun()
    else:
      st.warning(
          "Nessun Hotel o indirizzo trovato. Prova a specificare via, numero"
          " civico o nome dell'hotel."
      )
elif hotel_rapido and (
    not centra_mappa or not richiesta_centro.strip()
):
  hotel_sel = cerca_hotel_locale(hotel_rapido, tutti_punti)
  if hotel_sel and st.session_state.get("etichetta_centro") != (
      f"Hotel: {hotel_sel['nome']}"
  ):
    st.session_state["mappa_centro"] = hotel_sel["coords"]
    st.session_state["mappa_zoom"] = 16
    st.session_state["etichetta_centro"] = f"Hotel: {hotel_sel['nome']}"
    st.session_state["punto_selezionato"] = None
    st.rerun()

st.divider()

# --- 2. TRE TOGGLE: CHIESE, MONUMENTI, RISTORANTI ---
col_t1, col_t2, col_t3, col_raggio = st.columns([1.2, 1.2, 1.2, 1.4])
with col_t1:
  mostra_chiese = st.toggle("🔴 :red[**Chiese**]", value=True)
with col_t2:
  mostra_monumenti = st.toggle("🔵 :blue[**Monumenti**]", value=True)
with col_t3:
  mostra_ristoranti = st.toggle("🟢 :green[**Ristoranti**]", value=True)
with col_raggio:
  raggio_km = st.slider(
      "Raggio di ricerca (km)",
      min_value=0.3,
      max_value=5.0,
      value=1.5,
      step=0.1,
  )

st.caption(f"📌 Punto centrale attivo: **{st.session_state['etichetta_centro']}**")

# Filtra i punti attivi intorno al centro scelto
centro_lat, centro_lon = st.session_state["mappa_centro"]
tipi_attivi = set()
if mostra_chiese:
  tipi_attivi.add("chiesa")
if mostra_monumenti:
  tipi_attivi.add("monumento")
if mostra_ristoranti:
  tipi_attivi.add("ristorante")

punti_intorno = []
for p in tutti_punti:
  if p["tipo"] in tipi_attivi:
    d_km = distanza_km(centro_lat, centro_lon, p["coords"][0], p["coords"][1])
    if d_km <= raggio_km:
      punti_intorno.append({
          **p,
          "distanza_km": d_km,
      })

punti_intorno.sort(key=lambda item: item["distanza_km"])

# --- 3. COSTRUZIONE MAPPA FOLIUM ---
m = folium.Map(
    location=st.session_state["mappa_centro"],
    zoom_start=st.session_state["mappa_zoom"],
    tiles="OpenStreetMap",
)

plugins.LocateControl(
    position="topleft",
    drawCircle=True,
    flyTo=True,
    strings={"title": "Centra sulla mia posizione GPS", "popup": "Ti trovi qui!"},
).add_to(m)

# Marker centrale (Hotel o Indirizzo scelto)
folium.Marker(
    location=st.session_state["mappa_centro"],
    popup=st.session_state["etichetta_centro"],
    tooltip=f"Centro: {st.session_state['etichetta_centro']}",
    icon=folium.Icon(color="black", icon="star", prefix="fa"),
).add_to(m)

# Cerchio del raggio intorno al punto scelto
folium.Circle(
    location=st.session_state["mappa_centro"],
    radius=raggio_km * 1000,
    color="#333333",
    weight=1.5,
    fill=True,
    fill_opacity=0.05,
).add_to(m)

livello_punti = folium.FeatureGroup(name="Punti intorno")

for p in punti_intorno:
  if p["tipo"] == "chiesa":
    colore_bordo, colore_riemp = "#8B0000", "#DC143C"
  elif p["tipo"] == "monumento":
    colore_bordo, colore_riemp = "#00008B", "#1E90FF"
  else:  # ristorante
    colore_bordo, colore_riemp = "#1E6B34", "#2ECC71"

  etichetta_tooltip = (
      f"{p['nome']} ({p['tipo'].capitalize()} - {p['distanza_km']:.2f} km)"
  )
  folium.CircleMarker(
      location=p["coords"],
      radius=8,
      color=colore_bordo,
      fill=True,
      fill_color=colore_riemp,
      fill_opacity=0.85,
      tooltip=etichetta_tooltip,
      popup=etichetta_tooltip,
  ).add_to(livello_punti)

output_mappa = st_folium(
    m,
    feature_group_to_add=livello_punti,
    use_container_width=True,
    height=560,
    key="mappa_roma_ncc",
    returned_objects=["last_object_clicked"],
)

# Se l'utente clicca un marker sulla mappa, aggiorna il punto selezionato
if output_mappa and output_mappa.get("last_object_clicked"):
  clicked = output_mappa["last_object_clicked"]
  c_lat, c_lon = clicked.get("lat"), clicked.get("lng")
  if c_lat is not None and c_lon is not None and punti_intorno:
    piu_vicino = min(
        punti_intorno,
        key=lambda item: distanza_km(
            c_lat, c_lon, item["coords"][0], item["coords"][1]
        ),
    )
    if (
        distanza_km(
            c_lat, c_lon, piu_vicino["coords"][0], piu_vicino["coords"][1]
        )
        < 0.05
    ):
      st.session_state["punto_selezionato"] = piu_vicino["nome"]

# --- 4. SELEZIONE PUNTO E PULSANTI GOOGLE MAPS / WAZE ---
st.divider()
st.subheader("🧭 Navigazione verso il punto scelto")

if not punti_intorno:
  st.info(
      "Nessun punto trovato con i toggle attivi in questo raggio. Attiva un"
      " toggle o aumenta il raggio di ricerca."
  )
else:
  opzioni_nomi = [p["nome"] for p in punti_intorno]
  indice_default = 0
  if st.session_state.get("punto_selezionato") in opzioni_nomi:
    indice_default = opzioni_nomi.index(st.session_state["punto_selezionato"])

  def _formatta_punto(nome_punto: str) -> str:
    elemento = next(item for item in punti_intorno if item["nome"] == nome_punto)
    return (
        f"{elemento['nome']} — {elemento['tipo'].capitalize()}"
        f" ({elemento['distanza_km']:.2f} km)"
    )

  punto_scelto_nome = st.selectbox(
      "Seleziona un punto (oppure clicca un marker sulla mappa):",
      options=opzioni_nomi,
      index=indice_default,
      format_func=_formatta_punto,
  )
  st.session_state["punto_selezionato"] = punto_scelto_nome

  punto_attivo = next(
      item for item in punti_intorno if item["nome"] == punto_scelto_nome
  )
  dest_lat, dest_lon = punto_attivo["coords"]

  url_google_maps = (
      f"https://www.google.com/maps/dir/?api=1&destination={dest_lat},{dest_lon}"
  )
  url_waze = f"https://waze.com/ul?ll={dest_lat},{dest_lon}&navigate=yes"

  st.write(
      f"**Destinazione selezionata:** {punto_attivo['nome']} "
      f"(`{dest_lat:.5f}, {dest_lon:.5f}`)"
  )

  col_gmaps, col_waze = st.columns(2)
  with col_gmaps:
    st.link_button(
        "🗺️ Apri in Google Maps",
        url=url_google_maps,
        use_container_width=True,
    )
  with col_waze:
    st.link_button(
        "🚗 Apri in Waze",
        url=url_waze,
        use_container_width=True,
    )
