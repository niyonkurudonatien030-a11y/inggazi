"""The 12-word recovery key. It is made once, shown once and never stored: the database keeps only its print."""
import secrets

WORDS = """inka amata ubuki inzuki umugati ibishyimbo ibigori umuceri ubunyobwa inanasi umuneke avoka indimu ibirayi imyumbati ibijumba
isoko inzira ikiraro umugezi ikiyaga umusozi ikibaya ishyamba igiti ikibabi imizi ururabo ubwatsi imvura izuba ukwezi
inyenyeri umuyaga igicu umucanga ibuye icyuma umuringa ubutaka amazi umuriro itara urumuri igicucu ijoro umunsi icyumweru
ishuri igitabo ikaramu urupapuro umwarimu umunyeshuri isomo ikibazo igisubizo ikarita ingazi urugi idirishya inzu igisenge intebe
ameza uburiri igitanda isahani ikiyiko igikombe inkono isafuriya isabune umwenda ishati inkweto ingofero umufuka igitenge urukwavu
inkoko ihene intama ingurube imbwa injangwe inyoni inuma igikona ifi inzovu intare ingagi inkende twiga imparage
ingoma inanga umuduri ikembe indirimbo imbyino umupira igare imodoka indege ubwato gari telefone radiyo mudasobwa isaha
umuganga umuhinzi umworozi umubaji umucuzi umwubatsi umutetsi umudozi umushoferi umwanditsi umuhanzi umucuruzi umuririmbyi umurobyi umuvumvu umusare""".split()


def new_key():
    return " ".join(secrets.choice(WORDS) for _ in range(12))


def same_shape(words):
    return " ".join(words.lower().replace(",", " ").split())
