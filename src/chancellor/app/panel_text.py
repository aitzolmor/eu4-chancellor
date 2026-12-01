"""The panel's texts written by Python, in the panel's language (D-113).

Alerts, the campaign journal's events, the war plan, goal progress and the autonomous
mode's diary are built in English: the same sentences go to Claude through the MCP
tools, and Claude answers in the player's language anyway. The panel shows them
to the player directly, so :func:`translate` turns them into French or Spanish on the
way out, by matching each sentence against English templates.

A template is the English sentence with ``{name}`` placeholders. What a placeholder
catches is translated again (a list of provinces, a nested reason), so templates can be
combined. Long sentences joined by ``"; "`` are split and each part is matched on its
own. A sentence no template matches is left in English: missing a template never
breaks the panel. The test suite runs the producers and checks they are covered.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable
from typing import Any

LANGUAGES = ("en", "fr", "es")

# (English, Spanish, French). More specific templates first: the first match wins.
TEMPLATES: list[tuple[str, str, str]] = [
    # --- Lists and small pieces --------------------------------------------------------
    ("{items} and {n} more", "{items} y {n} más", "{items} et {n} de plus"),
    ("{name} (declared {date})", "{name} (declarada el {date})", "{name} (déclarée le {date})"),
    ("{text} (since {date})", "{text} (desde {date})", "{text} (depuis le {date})"),
    ("✓ {text}", "✓ {text}", "✓ {text}"),
    # --- Alerts (context.alerts) -------------------------------------------------------
    ("At war: {name}", "En guerra: {name}", "En guerre : {name}"),
    (
        "Coalition of 1 country against you",
        "Coalición de 1 país contra ti",
        "Coalition d'un pays contre vous",
    ),
    (
        "Coalition of {n} countries against you",
        "Coalición de {n} países contra ti",
        "Coalition de {n} pays contre vous",
    ),
    (
        "{n} more could join a coalition (50+ AE): {names}",
        "{n} más podrían unirse a una coalición (50+ de expansión agresiva): {names}",
        "{n} de plus pourraient rejoindre une coalition (50+ d'expansion agressive) : {names}",
    ),
    (
        "Truce with {name} (rival) ends around {date} (estimate)",
        "La tregua con {name} (rival) termina hacia {date} (estimación)",
        "La trêve avec {name} (rival) se termine vers le {date} (estimation)",
    ),
    (
        "Truce with {name} (neighbour) ends around {date} (estimate)",
        "La tregua con {name} (vecino) termina hacia {date} (estimación)",
        "La trêve avec {name} (voisin) se termine vers le {date} (estimation)",
    ),
    (
        "Losing {x} ducats a month",
        "Pierdes {x} ducados al mes",
        "Vous perdez {x} ducats par mois",
    ),
    (
        "1 loan, {d} ducats of debt",
        "1 préstamo, {d} ducados de deuda",
        "1 prêt, {d} ducats de dette",
    ),
    (
        "{n} loans, {d} ducats of debt",
        "{n} préstamos, {d} ducados de deuda",
        "{n} prêts, {d} ducats de dette",
    ),
    ("Overextension {x}%", "Sobreextensión {x}%", "Surextension {x} %"),
    ("War exhaustion {x}", "Cansancio bélico {x}", "Lassitude de guerre {x}"),
    ("Stability {x}", "Estabilidad {x}", "Stabilité {x}"),
    (
        "Administrative power at {v} of {cap}: spend it before it is wasted",
        "Poder administrativo en {v} de {cap}: gástalo antes de perderlo",
        "Pouvoir administratif à {v} sur {cap} : dépensez-le avant de le perdre",
    ),
    (
        "Diplomatic power at {v} of {cap}: spend it before it is wasted",
        "Poder diplomático en {v} de {cap}: gástalo antes de perderlo",
        "Pouvoir diplomatique à {v} sur {cap} : dépensez-le avant de le perdre",
    ),
    (
        "Military power at {v} of {cap}: spend it before it is wasted",
        "Poder militar en {v} de {cap}: gástalo antes de perderlo",
        "Pouvoir militaire à {v} sur {cap} : dépensez-le avant de le perdre",
    ),
    (
        "{titles} can be proposed (imperial authority {a})",
        "Se puede proponer: {titles} (autoridad imperial {a})",
        "Peut être proposé : {titles} (autorité impériale {a})",
    ),
    (
        "Can be taken now: {names}",
        "Se puede tomar ya: {names}",
        "Peut être pris maintenant : {names}",
    ),
    (
        "1 mission can be completed: {names}",
        "1 misión se puede completar: {names}",
        "1 mission peut être accomplie : {names}",
    ),
    (
        "{n} missions can be completed: {names}",
        "{n} misiones se pueden completar: {names}",
        "{n} missions peuvent être accomplies : {names}",
    ),
    # --- The campaign journal's events (player.journal.changes) ------------------------
    ("Gained {items}", "Ganadas: {items}", "Gagnées : {items}"),
    ("Lost {items}", "Perdidas: {items}", "Perdues : {items}"),
    ("Cored {items}", "Núcleo creado en {items}", "Cœur créé à {items}"),
    ("War began: {items}", "Empezó la guerra: {items}", "Guerre déclarée : {items}"),
    ("War ended: {items}", "Terminó la guerra: {items}", "Guerre terminée : {items}"),
    ("New ally: {items}", "Nuevo aliado: {items}", "Nouvel allié : {items}"),
    (
        "Alliance ended with: {items}",
        "Fin de la alianza con: {items}",
        "Fin de l'alliance avec : {items}",
    ),
    ("New subject: {items}", "Nuevo súbdito: {items}", "Nouveau sujet : {items}"),
    ("No longer a subject: {items}", "Ya no es súbdito: {items}", "N'est plus un sujet : {items}"),
    ("New rival: {items}", "Nuevo rival: {items}", "Nouveau rival : {items}"),
    ("No longer a rival: {items}", "Ya no es rival: {items}", "N'est plus un rival : {items}"),
    ("Truce began with: {items}", "Tregua con: {items}", "Trêve avec : {items}"),
    (
        "Truce ended with: {items}",
        "Fin de la tregua con: {items}",
        "Fin de la trêve avec : {items}",
    ),
    (
        "Joined the coalition against you: {items}",
        "Se unió a la coalición contra ti: {items}",
        "A rejoint la coalition contre vous : {items}",
    ),
    (
        "Left the coalition against you: {items}",
        "Dejó la coalición contra ti: {items}",
        "A quitté la coalition contre vous : {items}",
    ),
    (
        "New ruler: {name} (after {old})",
        "Nuevo gobernante: {name} (tras {old})",
        "Nouveau souverain : {name} (après {old})",
    ),
    ("New heir: {name}", "Nuevo heredero: {name}", "Nouvel héritier : {name}"),
    ("No heir any more", "Ya no hay heredero", "Plus d'héritier"),
    ("New idea group: {name}", "Nuevo grupo de ideas: {name}", "Nouveau groupe d'idées : {name}"),
    ("{name}: {a} → {b} ideas", "{name}: {a} → {b} ideas", "{name} : {a} → {b} idées"),
    ("New Emperor: {name}", "Nuevo emperador: {name}", "Nouvel empereur : {name}"),
    (
        "Imperial reform passed: {items}",
        "Reforma imperial aprobada: {items}",
        "Réforme impériale adoptée : {items}",
    ),
    (
        "Can now be taken: {items}",
        "Ya se puede tomar: {items}",
        "Peut maintenant être pris : {items}",
    ),
    ("Mission ready: {items}", "Misión lista: {items}", "Mission prête : {items}"),
    (
        "Administrative technology: {a} → {b}",
        "Tecnología administrativa: {a} → {b}",
        "Technologie administrative : {a} → {b}",
    ),
    (
        "Diplomatic technology: {a} → {b}",
        "Tecnología diplomática: {a} → {b}",
        "Technologie diplomatique : {a} → {b}",
    ),
    (
        "Military technology: {a} → {b}",
        "Tecnología militar: {a} → {b}",
        "Technologie militaire : {a} → {b}",
    ),
    (
        "Great power rank: {a} → {b}",
        "Puesto de gran potencia: {a} → {b}",
        "Rang de grande puissance : {a} → {b}",
    ),
    ("Numbers: {items}", "Cifras: {items}", "Chiffres : {items}"),
    # The numbers in "Numbers: …" (player.journal.NUMBERS), one "label a → b" each.
    ("treasury {a} → {b}", "tesoro {a} → {b}", "trésor {a} → {b}"),
    ("income {a} → {b}", "ingresos {a} → {b}", "revenus {a} → {b}"),
    ("expenses {a} → {b}", "gastos {a} → {b}", "dépenses {a} → {b}"),
    ("manpower {a} → {b}", "mano de obra {a} → {b}", "effectifs {a} → {b}"),
    ("regiments {a} → {b}", "regimientos {a} → {b}", "régiments {a} → {b}"),
    ("ships {a} → {b}", "barcos {a} → {b}", "navires {a} → {b}"),
    ("loans {a} → {b}", "préstamos {a} → {b}", "prêts {a} → {b}"),
    ("development {a} → {b}", "desarrollo {a} → {b}", "développement {a} → {b}"),
    ("provinces {a} → {b}", "provincias {a} → {b}", "provinces {a} → {b}"),
    ("stability {a} → {b}", "estabilidad {a} → {b}", "stabilité {a} → {b}"),
    ("prestige {a} → {b}", "prestigio {a} → {b}", "prestige {a} → {b}"),
    ("war exhaustion {a} → {b}", "cansancio bélico {a} → {b}", "lassitude de guerre {a} → {b}"),
    ("overextension % {a} → {b}", "sobreextensión % {a} → {b}", "surextension % {a} → {b}"),
    (
        "countries at 50+ AE {a} → {b}",
        "países con 50+ de expansión agresiva {a} → {b}",
        "pays à 50+ d'expansion agressive {a} → {b}",
    ),
    # --- The war plan (context.war_plan) -----------------------------------------------
    (
        "Ask for peace now: a war score of {s} covers {names} "
        "(get_peace_options for every term; prepare_action make_peace)",
        "Pide la paz ya: una puntuación de guerra de {s} cubre {names}",
        "Demandez la paix maintenant : un score de guerre de {s} couvre {names}",
    ),
    (
        "Ask for peace now: a war score of {s} covers {names}",
        "Pide la paz ya: una puntuación de guerra de {s} cubre {names}",
        "Demandez la paix maintenant : un score de guerre de {s} couvre {names}",
    ),
    (
        "The war goes badly ({s}): look at get_peace_options for a white peace "
        "before it costs land",
        "La guerra va mal ({s}): plantéate una paz blanca antes de que cueste territorio",
        "La guerre tourne mal ({s}) : envisagez une paix blanche avant de perdre des terres",
    ),
    (
        "Seek battle: their largest army ({army}, {n} regiments) is in {where}; "
        "your side has {ours} regiments",
        "Busca batalla: su mayor ejército ({army}, {n} regimientos) está en {where}; "
        "tu bando tiene {ours} regimientos",
        "Cherchez la bataille : leur plus grande armée ({army}, {n} régiments) est à {where} ; "
        "votre camp a {ours} régiments",
    ),
    (
        "Avoid their largest army ({army}, {n} regiments, in {where}): besiege away from it "
        "and merge your armies first (your side: {ours})",
        "Evita su mayor ejército ({army}, {n} regimientos, en {where}): asedia lejos de él "
        "y une antes tus ejércitos (tu bando: {ours})",
        "Évitez leur plus grande armée ({army}, {n} régiments, à {where}) : assiégez loin "
        "d'elle et regroupez d'abord vos armées (votre camp : {ours})",
    ),
    (
        "They have no army in the field: besiege freely",
        "No tienen ejército en campaña: asedia con libertad",
        "Ils n'ont aucune armée en campagne : assiégez librement",
    ),
    (
        "Retake your side's {n} occupied provinces: they cost war score",
        "Recupera las {n} provincias ocupadas de tu bando: restan puntuación de guerra",
        "Reprenez les {n} provinces occupées de votre camp : elles coûtent du score de guerre",
    ),
    (
        "All of the war leader's land is held. {rest}",
        "Toda la tierra del líder de la guerra está ocupada. {rest}",
        "Toutes les terres du meneur de guerre sont tenues. {rest}",
    ),
    (
        "If you fight on instead, besiege {name} first: {why}",
        "Si sigues luchando, asedia primero {name}: {why}",
        "Si vous continuez à combattre, assiégez d'abord {name} : {why}",
    ),
    (
        "Besiege {name} first: {why}",
        "Asedia primero {name}: {why}",
        "Assiégez d'abord {name} : {why}",
    ),
    (
        "send {army} ({n} moves away), about {d} days",
        "envía {army} (a {n} movimientos), unos {d} días",
        "envoyez {army} (à {n} mouvements), environ {d} jours",
    ),
    (
        "send {army} (1 move away), about {d} days",
        "envía {army} (a 1 movimiento), unos {d} días",
        "envoyez {army} (à 1 mouvement), environ {d} jours",
    ),
    (
        "send {army} ({n} moves away)",
        "envía {army} (a {n} movimientos)",
        "envoyez {army} (à {n} mouvements)",
    ),
    (
        "send {army} (1 move away)",
        "envía {army} (a 1 movimiento)",
        "envoyez {army} (à 1 mouvement)",
    ),
    ("{army} is already there", "{army} ya está allí", "{army} y est déjà"),
    (
        "no army of yours reaches it by land: ship one there (it has a coast)",
        "ningún ejército tuyo llega por tierra: llévalo en barco (tiene costa)",
        "aucune de vos armées n'y arrive par terre : envoyez-en une par mer (elle a une côte)",
    ),
    (
        "a level {lvl} fort: about {m} months with {a} artillery (+{b})",
        "un fuerte de nivel {lvl}: unos {m} meses con {a} de artillería (+{b})",
        "un fort de niveau {lvl} : environ {m} mois avec {a} d'artillerie (+{b})",
    ),
    (
        "{n} artillery regiments give the full +5",
        "{n} regimientos de artillería dan el +5 completo",
        "{n} régiments d'artillerie donnent le +5 complet",
    ),
    (
        "your general's siege skill adds +{n}",
        "la habilidad de asedio de tu general suma +{n}",
        "la compétence de siège de votre général ajoute +{n}",
    ),
    (
        "the siege is under way: status +{s}, {b} breaches",
        "el asedio está en marcha: estado +{s}, {b} brechas",
        "le siège est en cours : statut +{s}, {b} brèches",
    ),
    (
        "blockade its coast with a fleet: about {m} months",
        "bloquea su costa con una flota: unos {m} meses",
        "bloquez sa côte avec une flotte : environ {m} mois",
    ),
    (
        "supply limit about {s} regiments, your army {a}: split it or it loses men to attrition",
        "límite de suministros unos {s} regimientos, tu ejército {a}: divídelo o perderá "
        "hombres por desgaste",
        "limite de ravitaillement environ {s} régiments, votre armée {a} : divisez-la ou "
        "elle perdra des hommes par attrition",
    ),
    # A siege's reasons (context.war_plan.SiegeTarget.why), joined by ", " (the last
    # template, "{a}, {b}", splits them).
    (
        "an ally of the war leader",
        "un aliado del líder de la guerra",
        "un allié du meneur de guerre",
    ),
    ("the war goal", "el objetivo de guerra", "le but de guerre"),
    ("their capital (garrison)", "su capital (guarnición)", "leur capitale (garnison)"),
    (
        "a fort ({lvl}): its land falls with it",
        "un fuerte ({lvl}): su tierra cae con él",
        "un fort ({lvl}) : ses terres tombent avec lui",
    ),
    ("your claim or core", "tu reclamación o núcleo", "votre revendication ou cœur"),
    ("development", "desarrollo", "développement"),
    ("{army}, already there", "{army}, ya allí", "{army}, déjà sur place"),
    ("{army}, 1 move", "{army}, 1 movimiento", "{army}, 1 mouvement"),
    ("{army}, {n} moves", "{army}, {n} movimientos", "{army}, {n} mouvements"),
    # Where the war score comes from (context.wars.war_score).
    (
        "the game's last quarterly check",
        "la última comprobación trimestral del juego",
        "le dernier contrôle trimestriel du jeu",
    ),
    (
        "the probe mod on {date}, exact",
        "el mod sonda el {date}, exacta",
        "le mod sonde le {date}, exact",
    ),
    (
        "the probe mod on {date}, to the nearest 5 below",
        "el mod sonda el {date}, redondeada a 5 por debajo",
        "le mod sonde le {date}, arrondi à 5 en dessous",
    ),
    ("unknown", "desconocida", "inconnu"),
    # --- Goal progress (player.goals) --------------------------------------------------
    (
        "{r} of {n} reached: {parts}",
        "{r} de {n} conseguidos: {parts}",
        "{r} sur {n} atteints : {parts}",
    ),
    ("{name} completed", "{name} completada", "{name} accomplie"),
    (
        "{name} locked (earlier missions first)",
        "{name} bloqueada (antes las misiones previas)",
        "{name} verrouillée (missions précédentes d'abord)",
    ),
    ("{name} can be completed now", "{name} se puede completar ya", "{name} peut être accomplie"),
    ("{name} can be taken now", "{name} se puede tomar ya", "{name} peut être pris maintenant"),
    ("{name} available", "{name} disponible", "{name} disponible"),
    (
        "{name}: {m} of {t} requirements met",
        "{name}: {m} de {t} requisitos cumplidos",
        "{name} : {m} conditions sur {t} remplies",
    ),
    (
        "{name}: {h} of {n} provinces with subjects",
        "{name}: {h} de {n} provincias con súbditos",
        "{name} : {h} provinces sur {n} avec les sujets",
    ),
    (
        "{name}: {h} of {n} provinces",
        "{name}: {h} de {n} provincias",
        "{name} : {h} provinces sur {n}",
    ),
    ("{name} is gone", "{name} ya no existe", "{name} n'existe plus"),
    ("{name} still exists", "{name} sigue existiendo", "{name} existe encore"),
    ("{name} is your subject", "{name} es tu súbdito", "{name} est votre sujet"),
    ("{name} is not your subject", "{name} no es tu súbdito", "{name} n'est pas votre sujet"),
    (
        "{text} (now {v}, live)",
        "{text} (ahora {v}, en directo)",
        "{text} (maintenant {v}, en direct)",
    ),
    ("{text} (now {v})", "{text} (ahora {v})", "{text} (maintenant {v})"),
    # Watches and measured numbers (player.watches.describe): "<metric> of <who> <op> <v>".
    (
        "{metric} of you with {other} is true",
        "{metric} con {other}: sí",
        "{metric} avec {other} : oui",
    ),
    (
        "{metric} of you with {other} is false",
        "{metric} con {other}: no",
        "{metric} avec {other} : non",
    ),
    ("{metric} of you is true", "{metric}: sí", "{metric} : oui"),
    ("{metric} of you is false", "{metric}: no", "{metric} : non"),
    (
        "{metric} of you with {other} {op} {v}",
        "{metric} con {other} {op} {v}",
        "{metric} avec {other} {op} {v}",
    ),
    ("{metric} of you {op} {v}", "{metric} {op} {v}", "{metric} {op} {v}"),
    ("{metric} of {who} is true", "{metric} de {who}: sí", "{metric} de {who} : oui"),
    ("{metric} of {who} is false", "{metric} de {who}: no", "{metric} de {who} : non"),
    ("{metric} of {who} {op} {v}", "{metric} de {who} {op} {v}", "{metric} de {who} {op} {v}"),
    # --- The autonomous mode (context.autonomy, the Claude tab) ------------------------
    (
        "{n} actions prepared, {d} seen done",
        "{n} acciones preparadas, {d} vistas hechas",
        "{n} actions préparées, {d} vues faites",
    ),
    (
        "1 action prepared, {d} seen done",
        "1 acción preparada, {d} vistas hechas",
        "1 action préparée, {d} vues faites",
    ),
    (
        "Goal #{n}: {text} ({mode} mode)",
        "Objetivo n.º {n}: {text} (modo {mode})",
        "Objectif n°{n} : {text} (mode {mode})",
    ),
    (
        "Goal #{n}: {text} ({mode} mode{rest})",
        "Objetivo n.º {n}: {text} (modo {mode}{rest})",
        "Objectif n°{n} : {text} (mode {mode}{rest})",
    ),
    (
        "Current roadmap step: {step}",
        "Paso actual de la hoja de ruta: {step}",
        "Étape actuelle de la feuille de route : {step}",
    ),
    (
        "Carried on in a new conversation",
        "Continuado en una conversación nueva",
        "Poursuivi dans une nouvelle conversation",
    ),
    (
        "{title}: {outcome}. Why: {why}",
        "{title}: {outcome}. Por qué: {why}",
        "{title} : {outcome}. Pourquoi : {why}",
    ),
    (
        "{title} (#{n}): done, {result}",
        "{title} (n.º {n}): hecho, {result}",
        "{title} (n°{n}) : fait, {result}",
    ),
    (
        "{title} (#{n}): not done, {result}",
        "{title} (n.º {n}): no hecho, {result}",
        "{title} (n°{n}) : non fait, {result}",
    ),
    ("{title} (#{n}): allowed", "{title} (n.º {n}): permitida", "{title} (n°{n}) : autorisée"),
    ("{title} (#{n}): refused", "{title} (n.º {n}): rechazada", "{title} (n°{n}) : refusée"),
    (
        "not possible on this save",
        "no es posible en esta partida",
        "impossible sur cette sauvegarde",
    ),
    ("refused by the {mode} mode", "rechazada por el modo {mode}", "refusée par le mode {mode}"),
    (
        "to ask the player (a red line)",
        "hay que preguntar al jugador (una línea roja)",
        "à demander au joueur (une ligne rouge)",
    ),
    ("the player pressed Stop", "el jugador pulsó Parar", "le joueur a appuyé sur Arrêter"),
    ("the goal is reached", "se ha alcanzado el objetivo", "l'objectif est atteint"),
    (
        "the time limit ({date}) has passed",
        "ha pasado el plazo ({date})",
        "le délai ({date}) est passé",
    ),
    ("the country went bankrupt", "el país ha entrado en bancarrota", "le pays a fait banqueroute"),
    (
        "the war «{name}» is being lost (war score {s})",
        "se está perdiendo la guerra «{name}» (puntuación {s})",
        "la guerre «{name}» est en train d'être perdue (score {s})",
    ),
    ("stability fell to {s}", "la estabilidad bajó a {s}", "la stabilité est tombée à {s}"),
    (
        "rebels hold the capital",
        "los rebeldes tienen la capital",
        "les rebelles tiennent la capitale",
    ),
    (
        "rebels hold {n} provinces",
        "los rebeldes tienen {n} provincias",
        "les rebelles tiennent {n} provinces",
    ),
    (
        "a coalition of {n} countries has formed against you",
        "se ha formado una coalición de {n} países contra ti",
        "une coalition de {n} pays s'est formée contre vous",
    ),
    (
        "a coalition of 1 country has formed against you",
        "se ha formado una coalición de 1 país contra ti",
        "une coalition d'un pays s'est formée contre vous",
    ),
    ("running", "en marcha", "en cours"),
    ("stopped", "parado", "arrêté"),
    ("done", "terminado", "terminé"),
    ("ended", "terminado", "terminé"),
    # Last: anything joined by ", " (a siege's reasons, a list of names) part by part.
    ("{a}, {b}", "{a}, {b}", "{a}, {b}"),
]

# Single words that stand as placeholders' values: modes, watch metrics, plan labels.
WORDS: dict[str, tuple[str, str]] = {
    # The autonomous mode's modes.
    "prudent": ("prudente", "prudent"),
    "urgent": ("urgente", "urgent"),
    "desperate": ("desesperado", "désespéré"),
    "allowed": ("permitida", "autorisée"),
    "refused": ("rechazada", "refusée"),
    "; a drill": ("; un simulacro", "; un exercice"),
    # The player's plan (context.tools.PANEL_LABELS).
    "Goal": ("Objetivo", "Objectif"),
    "Want / limit": ("Deseo / límite", "Souhait / limite"),
    "Decision": ("Decisión", "Décision"),
    "Note": ("Nota", "Note"),
    "About you": ("Sobre ti", "À propos de vous"),
    # Watch metrics (player.watches.METRICS keys).
    "treasury": ("tesoro", "trésor"),
    "manpower": ("mano de obra", "effectifs"),
    "manpower_percent": ("mano de obra %", "effectifs %"),
    "adm_power": ("puntos administrativos", "points administratifs"),
    "dip_power": ("puntos diplomáticos", "points diplomatiques"),
    "mil_power": ("puntos militares", "points militaires"),
    "stability": ("estabilidad", "stabilité"),
    "war_exhaustion": ("cansancio bélico", "lassitude de guerre"),
    "overextension": ("sobreextensión", "surextension"),
    "prestige": ("prestigio", "prestige"),
    "adm_tech": ("tecnología administrativa", "technologie administrative"),
    "dip_tech": ("tecnología diplomática", "technologie diplomatique"),
    "mil_tech": ("tecnología militar", "technologie militaire"),
    "development": ("desarrollo", "développement"),
    "regiments": ("regimientos", "régiments"),
    "ae": ("expansión agresiva", "expansion agressive"),
    "countries_at_coalition_ae": (
        "países con 50+ de expansión agresiva",
        "pays à 50+ d'expansion agressive",
    ),
    "coalition_members": ("miembros de la coalición", "membres de la coalition"),
    "war_odds": ("probabilidades de guerra", "chances de guerre"),
    "at_war": ("en guerra", "en guerre"),
    "truce": ("tregua", "trêve"),
    "allied": ("aliado", "allié"),
    "exists": ("existe", "existe"),
    "year": ("año", "année"),
    "allies_at_war": ("aliados en guerras ajenas", "alliés en guerre sans vous"),
    "has_heir": ("tiene heredero", "a un héritier"),
    "ruler_age": ("edad del gobernante", "âge du souverain"),
    "loans": ("préstamos", "prêts"),
    "ruler_id": ("gobernante (id)", "souverain (id)"),
    "rebel_provinces": ("provincias en manos rebeldes", "provinces tenues par des rebelles"),
}


@functools.lru_cache(maxsize=1)
def _compiled() -> list[tuple[re.Pattern[str], str, str]]:
    found = []
    for english, spanish, french in TEMPLATES:
        pattern = re.escape(english)
        pattern = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", pattern)
        found.append((re.compile(f"^{pattern}$", re.DOTALL), spanish, french))
    return found


def translate(text: str, language: str, _depth: int = 0) -> str:
    """``text`` in ``language`` (``en``, ``fr`` or ``es``), or as it is when unknown."""
    if language not in ("es", "fr") or not text or _depth > 6:
        return text
    column = 0 if language == "es" else 1
    if text in WORDS:
        return WORDS[text][column]
    for pattern, spanish, french in _compiled():
        match = pattern.match(text)
        if match is None:
            continue
        values = {k: translate(v, language, _depth + 1) for k, v in match.groupdict().items()}
        return (spanish if language == "es" else french).format(**values)
    if "; " in text:  # a sentence made of parts: each part on its own
        return "; ".join(translate(part, language, _depth + 1) for part in text.split("; "))
    return text


def covered(text: str) -> bool:
    """Whether a template or word matches ``text`` (for the tests)."""
    if text in WORDS:
        return True
    if any(pattern.match(text) for pattern, _s, _f in _compiled()):
        return True
    return "; " in text and all(covered(part) for part in text.split("; "))


def translate_fields(data: Any, fields: Iterable[str], language: str) -> Any:
    """``data`` with the named fields translated, in dicts and lists at any depth."""
    if language == "en":
        return data
    names = frozenset(fields)
    if isinstance(data, list):
        return [translate_fields(item, names, language) for item in data]
    if isinstance(data, dict):
        out = {}
        for key, value in data.items():
            if key in names and isinstance(value, str):
                out[key] = translate(value, language)
            elif (
                key in names and isinstance(value, list) and all(isinstance(v, str) for v in value)
            ):
                out[key] = [translate(v, language) for v in value]
            else:
                out[key] = translate_fields(value, names, language)
        return out
    return data
