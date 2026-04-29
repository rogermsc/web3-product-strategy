"""
Filtra municipios elegiveis para Co.NE (Sudene + CAPAG A/B).

Sudene cobre os 9 estados do Nordeste + 168 municipios do norte de MG +
28 municipios do norte do ES (Lei 13.527/2017).
"""
import pandas as pd
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "capag-municipios.xlsx"

NE_UFS = {"AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"}

raw = pd.read_excel(SRC, sheet_name="CAPAG Ano Base 2024", header=None)
# Header is at row index 4 (after 2 blank/title rows + section header)
# Actual data: column 0 = ibge, col 1 = nome, col 2 = UF, col 69 = CAPAG
df = raw.iloc[5:, [0, 1, 2, 69]].copy()
df.columns = ["ibge", "nome", "uf", "capag"]
df = df.dropna(subset=["ibge", "capag"])
df["ibge"] = df["ibge"].astype(int).astype(str).str.zfill(7)
df["capag"] = df["capag"].astype(str).str.strip().str.upper()

eligible = df[df["capag"].isin(["A", "A+", "B", "B+"])].copy()

# Sudene NE
ne = eligible[eligible["uf"].isin(NE_UFS)].copy()

# Sudene MG (norte de MG - codigos IBGE de mesorregioes Norte de MG, Vale do Jequitinhonha,
# Vale do Mucuri e parte Noroeste). Lista oficial da Lei 13.527/2017 / SUDENE.
SUDENE_MG_IBGE = {
    "3100203", "3100401", "3100609", "3100708", "3101201", "3101631",
    "3101706", "3102001", "3102209", "3102506", "3102803", "3102902",
    "3103207", "3103306", "3103504", "3103603", "3104007", "3104106",
    "3104809", "3105004", "3105509", "3105608", "3105707", "3106002",
    "3106200", "3106705", "3107307", "3107802", "3107901", "3108206",
    "3108503", "3108602", "3108800", "3109204", "3109303", "3109501",
    "3109907", "3110004", "3110301", "3110400", "3110509", "3111002",
    "3111408", "3111606", "3111903", "3112000", "3112307", "3112802",
    "3113206", "3113305", "3113503", "3113800", "3114550", "3114600",
    "3114709", "3114808", "3115359", "3115458", "3115474", "3115607",
    "3116100", "3116209", "3116605", "3117009", "3117108", "3117206",
    "3118007", "3118304", "3118601", "3118700", "3118809", "3119401",
    "3119708", "3120300", "3120508", "3120904", "3121003", "3121201",
    "3121300", "3121706", "3121805", "3122108", "3122306", "3122454",
    "3122504", "3122900", "3123304", "3123502", "3123809", "3123908",
    "3124005", "3124302", "3124708", "3125003", "3125409", "3125508",
    "3125606", "3125804", "3125903", "3126000", "3126109", "3126307",
    "3126505", "3126604", "3126752", "3126802", "3127008", "3127107",
    "3127206", "3127404", "3127701", "3127909", "3129707", "3129806",
    "3130507", "3130804", "3130903", "3131000", "3131307", "3131704",
    "3131802", "3132107", "3132503", "3132701", "3132909", "3133006",
    "3133204", "3133303", "3133402", "3133600", "3134004", "3134202",
    "3134301", "3134400", "3134806", "3134905", "3135001", "3135209",
    "3135308", "3135407", "3135803", "3135902", "3136256", "3136306",
    "3136603", "3136801", "3136959", "3137502", "3137601", "3137809",
    "3137908", "3138005", "3138104", "3138203", "3138708", "3138807",
    "3139003", "3139201", "3139409", "3139508", "3140100", "3140159",
    "3140308", "3140456", "3140704", "3140902", "3141306", "3141504",
    "3141801", "3142106", "3142254", "3142304", "3142403",
}

# Sudene ES (norte do ES)
SUDENE_ES_IBGE = {
    "3200102", "3200201", "3200300", "3200359", "3200409", "3200508",
    "3200607", "3200805", "3200904", "3201001", "3201100", "3201159",
    "3201308", "3201506", "3201605", "3201803", "3201902", "3202009",
    "3202108", "3202207", "3202405", "3202504", "3202900", "3203205",
    "3203304", "3203403", "3203502", "3203601",
}

mg_es = eligible[eligible["ibge"].isin(SUDENE_MG_IBGE | SUDENE_ES_IBGE)].copy()

result = pd.concat([ne, mg_es]).drop_duplicates(subset=["ibge"]).sort_values(["uf", "nome"])
result = result.reset_index(drop=True)

print(f"Total elegiveis (CAPAG A/B em area Sudene): {len(result)}")
print(result["capag"].value_counts())
print(result["uf"].value_counts())

result.to_csv(HERE / "municipios_elegiveis.csv", index=False)
print(f"\nSalvo em: municipios_elegiveis.csv")
