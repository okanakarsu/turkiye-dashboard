"""Series codes and settings. Everything comes from the central bank's EVDS service."""
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
RAW, WEIGHTS, HISTORY = ROOT/'data/raw', ROOT/'data/weights', ROOT/'data/history'
OUT = ROOT/'docs/data.json'
API = 'https://evds3.tcmb.gov.tr/igmevdsms-dis/'

MAIN = {'all': 'TP.TUKFIY2025.GENEL', **{f'{i:02d}': f'TP.TUKFIY2025.{i:02d}' for i in range(1, 14)}}
EXPECT = {'markets': 'TP.ENFBEK.PKA12ENF', 'firms': 'TP.ENFBEK.IYA12ENF', 'households': 'TP.ENFBEK.HBA12ENF'}
SECTOR = {'Computer': 'G47NFOTH1', 'Equipment': 'G47NFOTH2', 'Food': 'G47FOOD', 'Fuel': 'G473',
          'Internet': 'G4791', 'Pharma': 'G47NFHLTH', 'Textile': 'G47NFCLTH'}
RETAIL = {**{f'{s}_volume': f'TP.TICSATENDMTEA.{c}' for s, c in SECTOR.items()},
          **{f'{s}_turnover': f'TP.CIROENDMTEA.TC.{c}' for s, c in SECTOR.items()}}
