"""Konfiguracja portali konkursowych OW NFZ."""
YEARS = [2026, 2027]

# runner: "cloud" = runner GitHuba, "pl" = self-hosted runner z polskim IP
PORTALS = [
    {"ow": "01", "woj": "dolnośląskie", "system": "kamsoft", "url": "https://aplikacje.nfz-wroclaw.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "02", "woj": "kujawsko-pomorskie", "system": "ap-pubpst", "url": "https://serwer-ks.nfz-bydgoszcz.pl/ap-pubpst/", "runner": "pl"},
    {"ow": "03", "woj": "lubelskie", "system": "ap-pubpst", "url": "https://www-2.nfz-lublin.pl/ap-pubpst/", "runner": "pl"},
    {"ow": "04", "woj": "lubuskie", "system": "kamsoft", "url": "https://portal.nfz-zielonagora.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "05", "woj": "łódzkie", "system": "kamsoft", "url": "https://aplikacje.nfz-lodz.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "06", "woj": "małopolskie", "system": "kamsoft", "url": "https://portal.nfz-krakow.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "07", "woj": "mazowieckie", "system": "ap-pubpst", "url": "https://snrl.nfz-warszawa.pl/ap-pubpst/", "runner": "cloud"},
    {"ow": "08", "woj": "opolskie", "system": "kamsoft", "url": "https://swiadczeniodawcy.nfz-opole.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "09", "woj": "podkarpackie", "system": "kamsoft", "url": "https://konkurs.nfz-rzeszow.pl/", "runner": "cloud"},
    {"ow": "10", "woj": "podlaskie", "system": "ap-pubpst", "url": "https://sdsikch.nfz-bialystok.pl/ap-pubpst/", "runner": "pl"},
    {"ow": "11", "woj": "pomorskie", "system": "kamsoft", "url": "https://konkurs.nfz-gdansk.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "12", "woj": "śląskie", "system": "kamsoft", "url": "https://ps.nfz-katowice.pl/CLO_WO/", "runner": "cloud"},
    {"ow": "13", "woj": "świętokrzyskie", "system": "ap-pubpst", "url": "https://aplikacje.nfz-kielce.pl/ap-pubpst/", "runner": "cloud"},
    {"ow": "14", "woj": "warmińsko-mazurskie", "system": "ap-pubpst", "url": "https://sds.nfz-olsztyn.pl/ap-pubpst/", "runner": "cloud"},
    {"ow": "15", "woj": "wielkopolskie", "system": "ap-pubpst", "url": "https://szoi.nfz.poznan.pl/ap-pubpst/", "runner": "pl"},
    {"ow": "16", "woj": "zachodniopomorskie", "system": "ap-pubpst", "url": "https://szoi.nfz-szczecin.pl/ap-pubpst/", "runner": "cloud"},
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
