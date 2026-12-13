import gzip
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from irve_site_access import reduce_access


class AccessTest(unittest.TestCase):
    def test_exact_points_and_public_fields_only(self):
        data = """id_station_itinerance;id_pdc_itinerance;condition_acces;implantation_station;observations
A;P1;Accès libre;Voirie;contact inconnu
A;P2;Accès réservé;Parking privé réservé à la clientèle;
B;P3;Accès libre;;Réservé aux salariés
C;P4;Accès libre;Voirie;
D;P5;Accès réservé;;
E;P6;Accès libre;Parking privé réservé à la clientèle;
D;P3;Accès libre;;
"""
        stations = [[s]+[None]*7+[[[None]*6+[points]]] for s,points in
                    [('A',['P1','P2']),('B',['P3']),('C',['P4']),('D',['P5']),('E',['P6'])]]
        result = reduce_access(data.encode(), gzip.compress(json.dumps(stations).encode()))
        self.assertEqual(result, dict(A='mixed',B='restricted',C='open',D='conditional',E='customers'))


if __name__ == '__main__':
    unittest.main()
