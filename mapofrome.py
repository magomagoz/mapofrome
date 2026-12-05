import json
import math
import os
import urllib.parse
import urllib.request
import folium
from folium import plugins
import streamlit as st
from streamlit_folium import st_folium
from branca.element import MacroElement
from jinja2 import Template

class PopupDurata3Sec(MacroElement):

  def __init__(self):
    super().__init__()
    self._template = Template("""
            {% macro script(this, kwargs) %}
                var map = {{ this._parent.get_name() }};
                map.on('popupopen', function(e) {
                    var layer = e.popup;
                    setTimeout(function() {
                        map.closePopup(layer);
                    }, 3000);
                });
            {% endmacro %}
        """)

m.add_child(PopupDurata3Sec())

# Configurazione schermo intero
st.set_page_config(layout="wide")

if os.path.exists("banner.png"):
  st.image("banner.png")

st.title("🗺️ Mappa di Roma per NCC")
st.write(
    "Imposta la **Partenza** (indirizzo o hotel), filtra i punti intorno e"
    " **clicca un punto sulla mappa** per impostare la destinazione."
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
          "indirizzo": str(props.get("indirizzo", "")).strip(),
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


def imposta_partenza(coords: list[float], etichetta: str, zoom: int = 16) -> None:
  """Aggiorna il centro della mappa e la partenza attiva per la navigazione."""
  st.session_state["mappa_centro"] = coords
  st.session_state["mappa_zoom"] = zoom
  st.session_state["etichetta_centro"] = etichetta
  st.session_state["partenza_coords"] = coords
  st.session_state["partenza_etichetta"] = etichetta
  st.session_state["destinazione_clicccata"] = None


# --- STATO DELLA SESSIONE ---
if "mappa_centro" not in st.session_state:
  st.session_state["mappa_centro"] = [41.8955, 12.4823]
if "mappa_zoom" not in st.session_state:
  st.session_state["mappa_zoom"] = 15
if "etichetta_centro" not in st.session_state:
  st.session_state["etichetta_centro"] = "Centro Roma"
if "partenza_coords" not in st.session_state:
  st.session_state["partenza_coords"] = st.session_state["mappa_centro"]
if "partenza_etichetta" not in st.session_state:
  st.session_state["partenza_etichetta"] = st.session_state["etichetta_centro"]
if "ultimo_hotel_menu" not in st.session_state:
  st.session_state["ultimo_hotel_menu"] = ""
if "destinazione_clicccata" not in st.session_state:
  st.session_state["destinazione_clicccata"] = None

mtime_geojson = (
    os.path.getmtime(FILE_GEOJSON) if os.path.exists(FILE_GEOJSON) else 0.0
)
tutti_punti = carica_geojson(FILE_GEOJSON, mtime_geojson)

if not os.path.exists(FILE_GEOJSON):
  st.error(
      f"File `{FILE_GEOJSON}` non trovato su GitHub! Controlla che sia nella"
      " cartella principale."
  )

# --- 1. PARTENZA: INDIRIZZO NEL CAMPO O HOTEL DAL MENU ---
lista_hotel = sorted(
    [p["nome"] for p in tutti_punti if p["tipo"] == "hotel"],
    key=str.lower,
)

col_input, col_btn = st.columns([4, 1])
with col_input:
  richiesta_centro = st.text_input(
      "📍 Partenza — Inserisci un indirizzo o un Hotel",
      placeholder="Es. Via del Tritone 95 oppure Hotel de Russie",
  )
with col_btn:
  st.write("")
  st.write("")
  centra_mappa = st.button("🎯 Centra mappa", use_container_width=True)

if lista_hotel:
  hotel_rapido = st.selectbox(
      "🏨 Oppure scegli l'Hotel di partenza dal menu:",
      options=[""] + lista_hotel,
      index=0,
  )
else:
  hotel_rapido = ""

if centra_mappa and richiesta_centro.strip():
  hotel_trovato = cerca_hotel_locale(richiesta_centro, tutti_punti)
  if hotel_trovato:
    st.session_state["ultimo_hotel_menu"] = ""
    imposta_partenza(
        hotel_trovato["coords"],
        f"Hotel: {hotel_trovato['nome']}",
        zoom=16,
    )
    st.rerun()
  else:
    with st.spinner("Ricerca coordinate in corso..."):
      geo = geocodifica_indirizzo(richiesta_centro)
    if geo:
      lat, lon, nome_luogo = geo
      st.session_state["ultimo_hotel_menu"] = ""
      imposta_partenza([lat, lon], nome_luogo, zoom=16)
      st.rerun()
    else:
      st.warning(
          "Nessun Hotel o indirizzo trovato. Prova a specificare via, numero"
          " civico o nome dell'hotel."
      )
elif hotel_rapido != st.session_state["ultimo_hotel_menu"]:
  st.session_state["ultimo_hotel_menu"] = hotel_rapido
  if hotel_rapido:
    hotel_sel = cerca_hotel_locale(hotel_rapido, tutti_punti)
    if hotel_sel:
      imposta_partenza(
          hotel_sel["coords"],
          f"Hotel: {hotel_sel['nome']}",
          zoom=16,
      )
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
      min_value=0.1,
      max_value=5.0,
      value=1.0,
      step=0.1,
  )

st.caption(f"📌 Partenza attiva: **{st.session_state['partenza_etichetta']}**")

# Filtra i punti attivi intorno al punto scelto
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

m.add_child(PopupDurata3Sec())

plugins.LocateControl(
    position="topleft",
    drawCircle=True,
    flyTo=True,
    strings={"title": "Centra sulla mia posizione GPS", "popup": "Ti trovi qui!"},
).add_to(m)

# Marker partenza (Hotel o Indirizzo scelto)
folium.Marker(
    location=st.session_state["partenza_coords"],
    popup=f"Partenza: {st.session_state['partenza_etichetta']}",
    tooltip=f"Partenza: {st.session_state['partenza_etichetta']}",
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

  dettaglio_ind = f" — {p['indirizzo']}" if p.get("indirizzo") else ""
  etichetta_tooltip = (
      f"{p['nome']}{dettaglio_ind} ({p['tipo'].capitalize()} - {p['distanza_km']:.2f} km)"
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

# Aggiorna la destinazione quando l'utente clicca un marker o un punto sulla mappa
if output_mappa and output_mappa.get("last_object_clicked"):
  clicked = output_mappa["last_object_clicked"]
  c_lat, c_lon = clicked.get("lat"), clicked.get("lng")
  if c_lat is not None and c_lon is not None:
    nuova_dest = None
    if punti_intorno:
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
        nuova_dest = {
            "nome": piu_vicino["nome"],
            "tipo": piu_vicino["tipo"],
            "indirizzo": piu_vicino.get("indirizzo", ""),
            "coords": piu_vicino["coords"],
        }

    if nuova_dest is None:
      nuova_dest = {
          "nome": "Punto cliccato sulla mappa",
          "tipo": "mappa",
          "indirizzo": "",
          "coords": [float(c_lat), float(c_lon)],
      }

    if st.session_state.get("destinazione_clicccata") != nuova_dest:
      st.session_state["destinazione_clicccata"] = nuova_dest
      st.rerun()

# --- 4. PULSANTI GOOGLE MAPS / WAZE PER IL PUNTO CLICCATO ---
st.divider()
st.subheader("🧭 Navigazione")

dest_info = st.session_state.get("destinazione_clicccata")
orig_lat, orig_lon = st.session_state["partenza_coords"]

st.write(
    f"**Partenza:** {st.session_state['partenza_etichetta']} "
    f"(`{orig_lat:.5f}, {orig_lon:.5f}`)"
)

if not dest_info:
  st.info(
      "Clicca un marker o un punto sulla mappa per impostare la destinazione"
      " e attivare i pulsanti Google Maps e Waze."
  )
else:
  dest_lat, dest_lon = dest_info["coords"]
  extra_ind = f" ({dest_info['indirizzo']})" if dest_info.get("indirizzo") else ""
  st.write(
      f"**Destinazione (clic su mappa):** {dest_info['nome']}{extra_ind} "
      f"(`{dest_lat:.5f}, {dest_lon:.5f}`)"
  )

  url_google_maps = (
      "https://www.google.com/maps/dir/?api=1"
      f"&destination={dest_lat},{dest_lon}"
      "&travelmode=driving"
  )
  url_waze = f"https://waze.com/ul?ll={dest_lat},{dest_lon}&navigate=yes"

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
