from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SEASON = "2026/2027"

# Niveaux de compétition. Les joueurs et les clubs sont comparés à leur niveau (les centiles
# du top 5 ne mélangent pas les autres ligues). Les coupes d'Europe servent seulement à mesurer
# l'écart de niveau entre ligues : leurs matchs sont importés, pas leurs effectifs.
TIERS = {
    "top5": {"label": "Top 5 européen", "short": "Top 5", "of": "du top 5"},
    "tremplin": {"label": "Tremplins européens", "short": "Tremplins", "of": "des ligues tremplins"},
    "d2": {"label": "Deuxièmes divisions", "short": "D2", "of": "des deuxièmes divisions"},
    "coupe": {"label": "Coupes d'Europe", "short": "Coupes", "of": "des coupes d'Europe"},
}

LEAGUES = {
    # top 5
    "ligue-1": {"id": "l_3FJFUl", "name": "Ligue 1", "country_code": "FRA", "tier": "top5", "bsd_id": 6},
    "laliga": {"id": "l_0ErfuF", "name": "LaLiga", "country_code": "ESP", "tier": "top5", "bsd_id": 3},
    "premier-league": {"id": "l_4WFCIZ", "name": "Premier League", "country_code": "ENG", "tier": "top5",
                       "bsd_id": 1},
    "serie-a": {"id": "l_0ALvwF", "name": "Serie A", "country_code": "ITA", "tier": "top5", "bsd_id": 4},
    "bundesliga": {"id": "l_1Isor4", "name": "Bundesliga", "country_code": "GER", "tier": "top5", "bsd_id": 5},
    # tremplins européens
    "eredivisie": {"id": "l_4H43wr", "name": "Eredivisie", "country_code": "NED", "tier": "tremplin",
                   "bsd_id": 10},
    "liga-portugal": {"id": "l_4QexZg", "name": "Liga Portugal", "country_code": "POR", "tier": "tremplin",
                      "bsd_id": 2},
    "pro-league": {"id": "l_2L6d1F", "name": "Pro League", "country_code": "BEL", "tier": "tremplin",
                   "bsd_id": 14},
    "super-lig": {"id": "l_0S1uaf", "name": "Süper Lig", "country_code": "TUR", "tier": "tremplin",
                  "bsd_id": 11},
    "scottish-premiership": {"id": "l_1LMdEO", "name": "Scottish Premiership", "country_code": "SCO",
                             "tier": "tremplin", "bsd_id": 13},
    "austrian-bundesliga": {"id": "l_3zsMpo", "name": "Bundesliga autrichienne", "country_code": "AUT",
                            "tier": "tremplin", "bsd_id": 96},
    "swiss-super-league": {"id": "l_4d6Bwl", "name": "Super League suisse", "country_code": "SUI",
                           "tier": "tremplin", "bsd_id": 15},
    "superligaen": {"id": "l_49Zmno", "name": "Superligaen", "country_code": "DEN", "tier": "tremplin",
                    "bsd_id": 84},
    # deuxièmes divisions
    "championship": {"id": "l_4DWyTT", "name": "Championship", "country_code": "ENG", "tier": "d2",
                     "bsd_id": 12},
    "ligue-2": {"id": "l_0275VP", "name": "Ligue 2", "country_code": "FRA", "tier": "d2", "bsd_id": 89},
    "2-bundesliga": {"id": "l_3hvsne", "name": "2. Bundesliga", "country_code": "GER", "tier": "d2",
                     "bsd_id": 94},
    "serie-b": {"id": "l_0jy5yE", "name": "Serie B", "country_code": "ITA", "tier": "d2", "bsd_id": 100},
    "laliga2": {"id": "l_3kyHLd", "name": "LaLiga2", "country_code": "ESP", "tier": "d2", "bsd_id": 38},
    # coupes d'Europe : matchs seulement
    "champions-league": {"id": "l_0bfbkO", "name": "Ligue des champions", "country_code": "EUR",
                         "tier": "coupe", "bsd_id": 7},
    "europa-league": {"id": "l_38d9HA", "name": "Ligue Europa", "country_code": "EUR", "tier": "coupe",
                      "bsd_id": 8},
    "conference-league": {"id": "l_2WZ2tt", "name": "Ligue Conférence", "country_code": "EUR",
                          "tier": "coupe", "bsd_id": 83},
}


def leagues_of_tier(tier: str) -> dict:
    return {key: cfg for key, cfg in LEAGUES.items() if cfg["tier"] == tier}


# Championnats nationaux : effectifs, profils et analyses
DOMESTIC_LEAGUES = {key: cfg for key, cfg in LEAGUES.items() if cfg["tier"] != "coupe"}
CUP_LEAGUES = [key for key, cfg in LEAGUES.items() if cfg["tier"] == "coupe"]
TOP_5_LEAGUES = leagues_of_tier("top5")
LEAGUE_PATTERN = "^(" + "|".join(LEAGUES) + ")$"
DOMESTIC_PATTERN = "^(" + "|".join(DOMESTIC_LEAGUES) + ")$"
TIER_PATTERN = "^(top5|tremplin|d2)$"


class Settings(BaseSettings):
    pitchapi_api_key: str
    pitchapi_base_url: str = "https://api.pitchapi.dev"
    bsd_api_key: str = ""
    # Assistant : fournisseurs de LLM gratuits (vide = fournisseur ignoré)
    groq_api_key: str = ""
    nvidia_api_key: str = ""
    openrouter_api_key: str = ""
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    # Limite de questions à l'assistant par visiteur et par jour (0 = pas de limite, en local).
    assistant_daily_limit: int = 0
    # Clé qui lève la limite (démos) : envoyée par le site dans l'en-tête X-FootIQ-Key.
    assistant_bypass_key: str = ""
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "ar_databall"
    postgres_user: str = "databall"
    postgres_password: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
