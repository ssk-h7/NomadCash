from database import engine
from sqlalchemy import text
from datetime import datetime

SOGLIA_COMMISSIONE = 300.0      # €  – soglia oltre cui scatta la commissione
IMPORTO_COMMISSIONE = 0.50      # €  – commissione per partecipante


class Viaggio:
    def __init__(self, id_viaggio=None, nome_viaggio=None, data_partenza=None,
                 data_fine=None, descrizione_itinerario=None, **kwargs):
        self.id_viaggio = id_viaggio
        self.nome = nome_viaggio
        self.data_p = data_partenza
        self.data_f = data_fine
        self.descrizione = descrizione_itinerario

    def create(self):
        query = text("""INSERT INTO viaggi (nome_viaggio, data_partenza, data_fine, descrizione_itinerario)
                        VALUES (:n, :p, :f, :d)""")
        with engine.begin() as conn:
            result = conn.execute(query, {
                "n": self.nome,
                "p": self.data_p,
                "f": self.data_f,
                "d": self.descrizione
            })
            self.id_viaggio = result.lastrowid

    def read(self):
        query = text("SELECT * FROM viaggi WHERE id_viaggio = :id")
        with engine.connect() as conn:
            res = conn.execute(query, {"id": self.id_viaggio}).mappings().fetchone()
            if res:
                self.nome = res['nome_viaggio']
                self.data_p = res['data_partenza']
                self.data_f = res['data_fine']
                self.descrizione = res['descrizione_itinerario']
                return dict(res)
            return None

    def update(self):
        query = text("""UPDATE viaggi SET nome_viaggio = :n, descrizione_itinerario = :d
                        WHERE id_viaggio = :id""")
        with engine.begin() as conn:
            conn.execute(query, {"n": self.nome, "d": self.descrizione, "id": self.id_viaggio})

    def delete(self):
        with engine.begin() as conn:
            check = conn.execute(text("SELECT COUNT(*) FROM spese WHERE id_viaggio=:id"),
                                 {"id": self.id_viaggio}).scalar()
            if check > 0:
                raise Exception("Cancellazione bloccata: esistono spese collegate.")
            conn.execute(text("DELETE FROM viaggi WHERE id_viaggio=:id"), {"id": self.id_viaggio})

    def find_viaggio_attivo(self):
        oggi = datetime.now().date()
        query = text("SELECT * FROM viaggi WHERE data_fine > :oggi ORDER BY data_partenza ASC LIMIT 1")
        with engine.connect() as conn:
            res = conn.execute(query, {"oggi": oggi}).mappings().fetchone()
            return dict(res) if res else None
    
    def find_viaggi_conclusi(self):
        oggi = datetime.now().date()
        query = text("SELECT * FROM viaggi WHERE data_fine <= :oggi ORDER BY data_fine DESC")
        with engine.connect() as conn:
            res = conn.execute(query, {"oggi": oggi}).mappings().all()
            return [dict(r) for r in res]

class Utente:
    def __init__(self, email, nome=None, avatar=None, admin=False):
        self.email = email
        self.nome = nome
        self.avatar = avatar
        self.admin = admin

    def create(self):
        if self.read():
            raise Exception(f"L'utente con email {self.email} esiste già.")
        query = text("""INSERT INTO utenti (email, nome, avatar, admin)
                        VALUES (:e, :n, :a, :adm)""")
        with engine.begin() as conn:
            conn.execute(query, {
                "e": self.email, "n": self.nome,
                "a": self.avatar, "adm": self.admin
            })

    def read(self):
        query = text("SELECT * FROM utenti WHERE email = :e")
        with engine.connect() as conn:
            res = conn.execute(query, {"e": self.email}).mappings().fetchone()
            if res:
                self.nome = res['nome']
                self.avatar = res['avatar']
                self.admin = bool(res['admin'])
                return dict(res)
            return None

    def update(self, nome=None, avatar_url=None):
        if nome:
            self.nome = nome
        if avatar_url:
            self.avatar = avatar_url
        query = text("UPDATE utenti SET nome = :n, avatar = :a WHERE email = :e")
        with engine.begin() as conn:
            conn.execute(query, {"n": self.nome, "a": self.avatar, "e": self.email})

    def delete(self):
        with engine.begin() as conn:
            check_spese = conn.execute(
                text("SELECT COUNT(*) FROM spese WHERE email_utente = :e"),
                {"e": self.email}
            ).scalar()
            if check_spese > 0:
                raise Exception("Cancellazione negata: l'utente ha delle spese registrate.")
            conn.execute(text("DELETE FROM utenti WHERE email = :e"), {"e": self.email})

    def diventa_admin(self):
        oggi = datetime.now().date()
        query_check = text("SELECT COUNT(*) FROM utenti WHERE email = :e AND admin = 1")
        query_viaggi = text("SELECT COUNT(*) FROM viaggi WHERE data_fine > :oggi")

        with engine.connect() as conn:
            is_already_admin = conn.execute(query_check, {"e": self.email}).scalar()
            viaggi_in_corso = conn.execute(query_viaggi, {"oggi": oggi}).scalar()
            if is_already_admin > 0 and viaggi_in_corso > 0:
                raise Exception("Hai già un viaggio attivo come Amministratore.")

        with engine.begin() as conn:
            conn.execute(text("UPDATE utenti SET admin = 1 WHERE email = :e"), {"e": self.email})
            self.admin = True

    def diventa_non_admin(self, id_viaggio):
        if not self.admin:
            return
        oggi = datetime.now().date()
        with engine.connect() as conn:
            res_v = conn.execute(
                text("SELECT data_fine FROM viaggi WHERE id_viaggio = :id"),
                {"id": id_viaggio}
            ).mappings().fetchone()
            if not res_v:
                raise Exception("Viaggio non trovato.")
            data_f = res_v['data_fine']
            if isinstance(data_f, str):
                data_f = datetime.strptime(data_f, '%Y-%m-%d').date()
            if oggi < data_f:
                raise Exception(f"Impossibile revocare admin: il viaggio termina il {data_f}.")
            spese_aperte = conn.execute(
                text("SELECT COUNT(*) FROM spese WHERE id_viaggio = :id AND pagata = 0"),
                {"id": id_viaggio}
            ).scalar()
            if spese_aperte > 0:
                raise Exception(f"Impossibile revocare admin: ci sono {spese_aperte} spese non saldate.")

        with engine.begin() as conn:
            conn.execute(text("UPDATE utenti SET admin = 0 WHERE email = :e"), {"e": self.email})
            self.admin = False


class Spesa:
    def __init__(self, id_spesa=None, id_viaggio=None, email_utente=None,
                 testo_messaggio=None, importo=0.0, categoria=None,
                 data_spesa=None, pagata=False, data_pagamento=None):
        self.id_spesa = id_spesa
        self.id_viaggio = id_viaggio
        self.email_utente = email_utente
        self.testo_messaggio = testo_messaggio
        self.importo = importo
        self.categoria = categoria
        self.data_spesa = data_spesa
        self.pagata = pagata
        self.data_pagamento = data_pagamento

    def create(self):
        if self.importo <= 0:
            raise ValueError("L'importo della spesa deve essere un valore positivo.")
        query = text("""
            INSERT INTO spese (id_viaggio, email_utente, testo_messaggio, importo, categoria, data_spesa, pagata)
            VALUES (:id_v, :email, :testo, :imp, :cat, :data, :pag)
        """)
        with engine.begin() as conn:
            result = conn.execute(query, {
                "id_v": self.id_viaggio,
                "email": self.email_utente,
                "testo": self.testo_messaggio,
                "imp": self.importo,
                "cat": self.categoria,
                "data": self.data_spesa or datetime.now().date(),
                "pag": int(self.pagata)
            })
            self.id_spesa = result.lastrowid

    def read(self):
        query = text("SELECT * FROM spese WHERE id_spesa = :id")
        with engine.connect() as conn:
            res = conn.execute(query, {"id": self.id_spesa}).mappings().fetchone()
            if res:
                self.id_viaggio = res['id_viaggio']
                self.email_utente = res['email_utente']
                self.testo_messaggio = res['testo_messaggio']
                self.importo = res['importo']
                self.categoria = res['categoria']
                self.data_spesa = res['data_spesa']
                self.pagata = bool(res['pagata'])
                self.data_pagamento = res['data_pagamento']
                return dict(res)
            return None

    def delete(self):
        self.read()
        if self.pagata:
            raise Exception("Impossibile eliminare una spesa già saldata.")
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM spese WHERE id_spesa = :id"), {"id": self.id_spesa})

    def segna_come_pagata(self):
        oggi = datetime.now().date()
        query = text("UPDATE spese SET pagata = 1, data_pagamento = :oggi WHERE id_spesa = :id")
        with engine.begin() as conn:
            conn.execute(query, {"oggi": oggi, "id": self.id_spesa})
            self.pagata = True
            self.data_pagamento = oggi

    def numero_viaggiatori(self):
        """Conta gli utenti unici con almeno una spesa in questo viaggio."""
        query = text("""
            SELECT COUNT(DISTINCT email_utente)
            FROM spese
            WHERE id_viaggio = :id_v
        """)
        with engine.connect() as conn:
            return conn.execute(query, {"id_v": self.id_viaggio}).scalar()

    # ------------------------------------------------------------------
    # COMMISSIONE DI GESTIONE
    # ------------------------------------------------------------------
    def _applica_commissione_se_dovuta(self):
        """
        Se il totale non saldato supera SOGLIA_COMMISSIONE e la commissione
        NON è ancora stata applicata in questa sessione di divisione, inserisce
        una spesa di IMPORTO_COMMISSIONE per ogni partecipante con pagata=1.

        Restituisce (bool: commissione_applicata, float: importo_totale_aggiunto)
        """
        oggi = datetime.now().date()

        with engine.connect() as conn:
            # Totale NON saldato (escludiamo le commissioni già inserite)
            totale = conn.execute(
                text("""SELECT COALESCE(SUM(importo), 0) FROM spese
                        WHERE id_viaggio = :id_v AND pagata = 0"""),
                {"id_v": self.id_viaggio}
            ).scalar()

            if totale <= SOGLIA_COMMISSIONE:
                return False, 0.0

            # Controlla se la commissione è già stata applicata oggi per evitare duplicati
            # (usiamo testo_messaggio come marker univoco per la sessione corrente)
            gia_applicata = conn.execute(
                text("""SELECT COUNT(*) FROM spese
                        WHERE id_viaggio = :id_v
                          AND categoria = 'Commissione'
                          AND data_spesa = :oggi"""),
                {"id_v": self.id_viaggio, "oggi": oggi}
            ).scalar()

            if gia_applicata > 0:
                return False, 0.0  # già applicata oggi, non dupliciamo

            # Recupera i partecipanti distinti
            partecipanti = conn.execute(
                text("""SELECT DISTINCT email_utente FROM spese
                        WHERE id_viaggio = :id_v AND pagata = 0"""),
                {"id_v": self.id_viaggio}
            ).fetchall()

        if not partecipanti:
            return False, 0.0

        # Inserisce la commissione per ogni partecipante (già pagata = 1)
        query_ins = text("""
        INSERT INTO spese
        (id_viaggio, email_utente, testo_messaggio, importo, categoria, data_spesa, pagata, data_pagamento)
        VALUES
        (:id_v, :email, :testo, :imp, 'Commissione', :oggi, 1, :oggi)
        """)
        with engine.begin() as conn:
            for row in partecipanti:
                conn.execute(query_ins, {
                    "id_v": self.id_viaggio,
                    "email": row[0],
                    "testo": "Commissione di gestione applicata automaticamente",
                    "imp": IMPORTO_COMMISSIONE,
                    "oggi": oggi
                })

        totale_aggiunto = len(partecipanti) * IMPORTO_COMMISSIONE
        return True, round(totale_aggiunto, 2)

    # ------------------------------------------------------------------
    # DIVISIONE EQUA
    # ------------------------------------------------------------------
    def divisione_equa(self):
        """
        Calcola la divisione delle spese non saldate.
        Se il totale supera la soglia, applica prima la commissione di gestione
        e poi ricalcola includendo queste nuove voci (già pagate).
        """
        # 1. Eventuale applicazione commissione
        commissione_applicata, importo_commissione = self._applica_commissione_se_dovuta()

        with engine.connect() as conn:
            # 2. Totale NON saldato dopo eventuale commissione
            totale_query = text("""SELECT COALESCE(SUM(importo), 0) FROM spese
                                   WHERE id_viaggio = :id_v AND pagata = 0""")
            totale_spese = conn.execute(totale_query, {"id_v": self.id_viaggio}).scalar() or 0

            # 3. Numero di partecipanti unici (spese non saldate)
            n_part_query = text("""SELECT COUNT(DISTINCT email_utente) FROM spese
                                   WHERE id_viaggio = :id_v AND pagata = 0""")
            n_partecipanti = conn.execute(n_part_query, {"id_v": self.id_viaggio}).scalar() or 0

            if n_partecipanti == 0:
                return None, "Nessuna spesa registrata per questo viaggio."

            quota_pro_capite = round(totale_spese / n_partecipanti, 2)

            # 4. Quanto ha effettivamente speso ogni utente (solo non saldato)
            spese_query = text("""
                SELECT email_utente, SUM(importo) as totale_pagato
                FROM spese
                WHERE id_viaggio = :id_v AND pagata = 0
                GROUP BY email_utente
            """)
            res = conn.execute(spese_query, {"id_v": self.id_viaggio}).mappings().all()

            bilanci = {}
            for r in res:
                bilanci[r['email_utente']] = round(r['totale_pagato'] - quota_pro_capite, 2)

        risultato = {
            "totale_viaggio": round(totale_spese, 2),
            "quota_individuale": quota_pro_capite,
            "bilanci": bilanci,
            "commissione_applicata": commissione_applicata,
            "importo_commissione": importo_commissione,
        }
        return risultato, None
