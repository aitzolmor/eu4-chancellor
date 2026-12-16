// The panel's own words in English, French and Spanish (D-111).
//
// The English text is the key: t("Checking…") gives the text in the chosen language, or
// the English one when a translation is missing. Placeholders are {name}, filled from vars.
// What Python writes (advice, alerts, the war plan's reasons) stays as Python wrote it.

export const LANGUAGES = { en: "English", fr: "Français", es: "Español" };

const FR = {
  // index.html
  "Chancellor": "Chancelier",
  "Reading your save…": "Lecture de votre sauvegarde…",
  "The API chat is on: each question is billed": "Le chat API est activé : chaque question est facturée",
  "Read the save again": "Relire la sauvegarde",
  "More options": "Plus d'options",
  "Dock beside the game": "Ancrer à côté du jeu",
  "Undock": "Détacher",
  "Back to the game": "Retour au jeu",
  "Opens pdx.tools in your browser and shows the latest save in Explorer, to drop it there":
    "Ouvre pdx.tools dans le navigateur et montre la dernière sauvegarde dans l'Explorateur, pour l'y déposer",
  "Open in PDX Tools": "Ouvrir dans PDX Tools",
  "Open the panel on the": "Ouvrir le panneau à",
  "◀ Left": "◀ Gauche",
  "Right ▶": "Droite ▶",
  "Chat in": "Discuter dans",
  "Turn on": "Activer",
  "Cancel": "Annuler",
  "Language": "Langue",
  "The chat runs in Claude Desktop and reads the same save.":
    "Le chat tourne dans Claude Desktop et lit la même sauvegarde.",
  "Claude is playing": "Claude joue",
  "Stop": "Arrêter",
  "Close": "Fermer",
  "Campaign": "Campagne",
  "Roadmap": "Feuille de route",
  "War": "Guerre",
  "Charts": "Graphiques",
  "Chat": "Chat",
  "Try again": "Réessayer",
  "Needs attention": "À surveiller",
  "Checking…": "Vérification…",
  "Your plan": "Votre plan",
  "Tell Claude your goals, what you rule out, or what to warn you about; they show here.":
    "Dites à Claude vos objectifs, ce que vous excluez ou ce qu'il doit surveiller ; ils s'affichent ici.",
  "Since your last save": "Depuis votre dernière sauvegarde",
  "Reading the roadmap…": "Lecture de la feuille de route…",
  "Reading the war…": "Lecture de la guerre…",
  "Reading the campaign journal…": "Lecture du journal de campagne…",
  "Ask anything about your campaign. Each question is billed to your API key.":
    "Posez n'importe quelle question sur votre campagne. Chaque question est facturée sur votre clé API.",
  "Ask the Chancellor…": "Demandez au Chancelier…",
  "Your question": "Votre question",
  "Send": "Envoyer",
  // panel.js: campaign
  "Watch: {text}": "Surveillance : {text}",
  "Seen: remove this watch": "Vu : retirer cette surveillance",
  "Nothing urgent.": "Rien d'urgent.",
  "Alerts unavailable: {error}": "Alertes indisponibles : {error}",
  "Watching": "Surveillé",
  "Remove from the plan": "Retirer du plan",
  "Since your last save ({date})": "Depuis votre dernière sauvegarde ({date})",
  "Nothing notable changed.": "Rien de notable n'a changé.",
  "Plan unavailable: {error}": "Plan indisponible : {error}",
  "read just now": "lu à l'instant",
  "read {n} min ago": "lu il y a {n} min",
  "read {n} h ago": "lu il y a {n} h",
  "The panel could not reach the Chancellor: {error}": "Le panneau n'a pas pu joindre le Chancelier : {error}",
  "New save {name}, reading…": "Nouvelle sauvegarde {name}, lecture…",
  "New save, reading…": "Nouvelle sauvegarde, lecture…",
  // panel.js: menu
  "Docked: panel and Claude Desktop on the second screen.": "Ancré : panneau et Claude Desktop sur le second écran.",
  "Docked: game on the left, panel and Claude Desktop on the right.":
    "Ancré : le jeu à gauche, le panneau et Claude Desktop à droite.",
  "Docking…": "Ancrage…",
  "Docked.": "Ancré.",
  " EU4 is not running; start it in borderless windowed mode.":
    " EU4 n'est pas lancé ; démarrez-le en mode fenêtré sans bordure.",
  "Windows are back where they were.": "Les fenêtres sont revenues à leur place.",
  "Drop the selected save on pdx.tools.": "Déposez la sauvegarde sélectionnée sur pdx.tools.",
  "opens or closes this panel over the game.": "ouvre ou ferme ce panneau par-dessus le jeu.",
  "brings Claude Desktop forward.": "met Claude Desktop au premier plan.",
  "API · {spent} of {budget} spent": "API · {spent} sur {budget} dépensés",
  "API chat on: {model}, up to {cap} a question.": "Chat API activé : {model}, jusqu'à {cap} par question.",
  // panel.js: war room
  "Regiments": "Régiments",
  "Infantry": "Infanterie",
  "Cavalry": "Cavalerie",
  "Artillery": "Artillerie",
  "Men": "Hommes",
  "Ships": "Navires",
  "Discipline": "Discipline",
  "Morale": "Moral",
  "Force": "Force",
  "Your side": "Votre camp",
  "Their side": "Leur camp",
  "Force: regiments × strength, what a regiment is worth (discipline, morale, damage, unit power and pips, the best general).":
    "Force : régiments × puissance, ce que vaut un régiment (discipline, moral, dégâts, puissance et pips des unités, le meilleur général).",
  "Country": "Pays",
  "Inf": "Inf",
  "Cav": "Cav",
  "Art": "Art",
  "Disc.": "Disc.",
  "Tact.": "Tact.",
  "Siege": "Siège",
  "Trad.": "Trad.",
  "Str.": "Puis.",
  "Sort by this column": "Trier par cette colonne",
  "Show the first {n}": "Afficher les {n} premiers",
  "Show all {n}": "Afficher les {n}",
  "War score {value}": "Score de guerre {value}",
  "Held by your side: {ours} provinces · by theirs: {theirs}. Score from {source}.":
    "Tenues par votre camp : {ours} provinces · par le leur : {theirs}. Score : {source}.",
  "Ask for peace now. ": "Demandez la paix maintenant. ",
  "war goal": "but de guerre",
  "The score covers: {names}.": "Le score couvre : {names}.",
  "What to do": "Que faire",
  "Sieges, in order": "Sièges, dans l'ordre",
  "Province": "Province",
  "Why": "Pourquoi",
  "Closest army": "Armée la plus proche",
  "Your side against theirs": "Votre camp contre le leur",
  "Countries": "Pays",
  "War room unavailable: {error}": "Salle de guerre indisponible : {error}",
  "At peace.": "En paix.",
  "Simulate a war": "Simuler une guerre",
  "Pick a country to see both sides as they would line up today, your allies and theirs included.": "Choisissez un pays pour voir les deux camps tels qu'ils se formeraient aujourd'hui, vos alliés et les siens compris.",
  "Any country, by name or tag": "N'importe quel pays, par nom ou tag",
  "Simulate": "Simuler",
  "Joins": "Entre",
  "Certain": "Certain",
  "Likely": "Probable",
  "Possible": "Possible",
  "Unlikely": "Peu probable",
  "your rival": "votre rival",
  "rivals you": "vous a pour rival",
  "neighbour": "voisin",
  "Working out who would fight…": "Calcul de qui combattrait…",
  "Could not simulate it: {error}": "Simulation impossible : {error}",
  "You against {name}": "Vous contre {name}",
  "Truce until about {date}: declaring now breaks it.": "Trêve jusqu'à environ {date} : déclarer maintenant la rompt.",
  "Allies of yours bound to defend them: {names}.": "Vos alliés tenus de le défendre : {names}.",
  "Coalition risk: {level}. They hold {ae} aggressive expansion against you; {count} countries in the world are at 50 or more.": "Risque de coalition : {level}. Il a {ae} d'expansion agressive contre vous ; {count} pays dans le monde sont à 50 ou plus.",
  "low": "faible",
  "medium": "moyen",
  "high": "élevé",
  "Tied to both sides, likely to stay out: {names}.": "Liés aux deux camps, resteront sans doute à l'écart : {names}.",
  "Expected: who is certain or likely to come": "Prévu : ceux qui viendront sûrement ou probablement",
  "Worst case, if every possible defender comes: {regiments} regiments, force {force}.": "Pire cas, si tous les défenseurs possibles viennent : {regiments} régiments, force {force}.",
  "Allies answer a call to arms by the game's own factors: trust, attitudes, other wars, truces, debt and distance. Hover a country to see them.": "Les alliés répondent à l'appel aux armes selon les facteurs du jeu : confiance, attitudes, autres guerres, trêves, dettes et distance. Survolez un pays pour les voir.",
  // panel.js: roadmap
  "Done": "Fait",
  "Now": "Maintenant",
  "Later": "Plus tard",
  "by {year}": "avant {year}",
  "late": "en retard",
  "Marked done by Claude.": "Marqué comme fait par Claude.",
  "Not measured: Claude marks it done when it is.": "Non mesuré : Claude le marque comme fait quand il l'est.",
  "Claude is drawing up the roadmap… it shows here as soon as it is saved.":
    "Claude rédige la feuille de route… elle s'affiche ici dès qu'elle est enregistrée.",
  "No roadmap yet. Claude plans the steps from your goals, the missions, the formable nations and where to expand; they show here, measured on every save.":
    "Pas encore de feuille de route. Claude planifie les étapes à partir de vos objectifs, des missions, des nations formables et des cibles d'expansion ; elles s'affichent ici, mesurées à chaque sauvegarde.",
  "Draw up a roadmap": "Rédiger une feuille de route",
  "The request appears in Claude Desktop as if you had typed it.":
    "La demande apparaît dans Claude Desktop comme si vous l'aviez tapée.",
  "Roadmap unavailable: {error}": "Feuille de route indisponible : {error}",
  "{done} of {total} steps done · drawn up on {date}": "{done} étapes sur {total} faites · rédigée le {date}",
  "Charts unavailable: {error}": "Graphiques indisponibles : {error}",
  // panel.js: API chat
  "Each question is billed to your API key: {model}, effort {effort}, up to {cap} a question. {spent} of {budget} spent so far. It stays on until you switch back or close the app.":
    "Chaque question est facturée sur votre clé API : {model}, effort {effort}, jusqu'à {cap} par question. {spent} sur {budget} dépensés jusqu'ici. Il reste activé jusqu'à ce que vous reveniez en arrière ou fermiez l'application.",
  "API chat on: questions are billed.": "Chat API activé : les questions sont facturées.",
  "Back to Claude Desktop.": "Retour à Claude Desktop.",
  "Answering…": "Réponse en cours…",
  "Thinking…": "Réflexion…",
  // panel.js: Claude
  "Start": "Début",
  "Decision": "Décision",
  "Event": "Événement",
  "Reasoning": "Raisonnement",
  "Checked": "Vérifié",
  "Progress": "Progrès",
  "Resumed": "Repris",
  "Claude has not played on its own yet.": "Claude n'a pas encore joué seul.",
  "Playing now": "En train de jouer",
  "Stopped: {reason}": "Arrêté : {reason}",
  "Goal #{goal}: {text} ({mode} mode).": "Objectif n°{goal} : {text} (mode {mode}).",
  " Stopping at its next step…": " Arrêt à sa prochaine étape…",
  " Drill: no clicks in the game.": " Exercice : aucun clic dans le jeu.",
  " Its decisions are in the Claude tab.": " Ses décisions sont dans l'onglet Claude.",
  "Claude stopped playing": "Claude a arrêté de jouer",
  "Goal #{goal}: {text}.": "Objectif n°{goal} : {text}.",
  "Claude stopped playing: {reason}.": "Claude a arrêté de jouer : {reason}.",
  // charts.js
  "Treasury (ducats)": "Trésor (ducats)",
  "Income and expenses (a month)": "Revenus et dépenses (par mois)",
  "Manpower (thousands)": "Effectifs (milliers)",
  "Development": "Développement",
  "Countries at 50+ AE": "Pays à 50+ d'expansion agressive",
  "Monthly income": "Revenu mensuel",
  "Income by source (a month)": "Revenus par source (par mois)",
  "Recurring expenses (a month)": "Dépenses récurrentes (par mois)",
  "One-off spending (a month)": "Dépenses ponctuelles (par mois)",
  "income": "revenus",
  "expenses": "dépenses",
  "one-off": "ponctuel",
  "One-off spending": "Dépenses ponctuelles",
  "Not enough saves recorded yet.": "Pas encore assez de sauvegardes enregistrées.",
  "Show the numbers as a table": "Afficher les chiffres dans un tableau",
  "Date": "Date",
  "Compare with:": "Comparer avec :",
  "Remove": "Retirer",
  "Stop comparing with {name}": "Ne plus comparer avec {name}",
  "Back to your rivals": "Revenir à vos rivaux",
  "your {basis}": "{basis}",
  "Add a country to compare with": "Ajouter un pays à comparer",
  "Add a country…": "Ajouter un pays…",
  "No saves recorded yet. Each save the Chancellor reads is added to the campaign journal; `chancellor journal --backfill` can add older ones.":
    "Aucune sauvegarde enregistrée. Chaque sauvegarde lue par le Chancelier s'ajoute au journal de campagne ; `chancellor journal --backfill` peut ajouter les plus anciennes.",
  "{n} saves, {first} to {last}. Dots on the time axis mark wars, rulers and provinces; hover a chart to see what happened at each save.":
    "{n} sauvegardes, du {first} au {last}. Les points sur l'axe du temps marquent guerres, souverains et provinces ; survolez un graphique pour voir ce qui s'est passé à chaque sauvegarde.",
  "Where the money comes from and goes": "D'où vient l'argent et où il va",
  "You and the {basis}": "Vous et {basis}",
  "rivals": "les rivaux",
  "great powers": "les grandes puissances",
  "countries you picked": "les pays choisis",
  "cost": "coût",
};

const ES = {
  // index.html
  "Chancellor": "Canciller",
  "Reading your save…": "Leyendo tu partida guardada…",
  "The API chat is on: each question is billed": "El chat por API está activo: cada pregunta se cobra",
  "Read the save again": "Volver a leer la partida",
  "More options": "Más opciones",
  "Dock beside the game": "Acoplar junto al juego",
  "Undock": "Desacoplar",
  "Back to the game": "Volver al juego",
  "Opens pdx.tools in your browser and shows the latest save in Explorer, to drop it there":
    "Abre pdx.tools en el navegador y muestra la última partida en el Explorador, para soltarla allí",
  "Open in PDX Tools": "Abrir en PDX Tools",
  "Open the panel on the": "Abrir el panel a la",
  "◀ Left": "◀ Izquierda",
  "Right ▶": "Derecha ▶",
  "Chat in": "Chat en",
  "Turn on": "Activar",
  "Cancel": "Cancelar",
  "Language": "Idioma",
  "The chat runs in Claude Desktop and reads the same save.":
    "El chat funciona en Claude Desktop y lee la misma partida.",
  "Claude is playing": "Claude está jugando",
  "Stop": "Parar",
  "Close": "Cerrar",
  "Campaign": "Campaña",
  "Roadmap": "Hoja de ruta",
  "War": "Guerra",
  "Charts": "Gráficas",
  "Chat": "Chat",
  "Try again": "Reintentar",
  "Needs attention": "Requiere atención",
  "Checking…": "Comprobando…",
  "Your plan": "Tu plan",
  "Tell Claude your goals, what you rule out, or what to warn you about; they show here.":
    "Cuéntale a Claude tus objetivos, lo que descartas o de qué avisarte; aparecen aquí.",
  "Since your last save": "Desde tu última partida guardada",
  "Reading the roadmap…": "Leyendo la hoja de ruta…",
  "Reading the war…": "Leyendo la guerra…",
  "Reading the campaign journal…": "Leyendo el diario de campaña…",
  "Ask anything about your campaign. Each question is billed to your API key.":
    "Pregunta lo que quieras sobre tu campaña. Cada pregunta se cobra a tu clave de API.",
  "Ask the Chancellor…": "Pregunta al Canciller…",
  "Your question": "Tu pregunta",
  "Send": "Enviar",
  // panel.js: campaign
  "Watch: {text}": "Vigilancia: {text}",
  "Seen: remove this watch": "Visto: quitar esta vigilancia",
  "Nothing urgent.": "Nada urgente.",
  "Alerts unavailable: {error}": "Alertas no disponibles: {error}",
  "Watching": "Vigilando",
  "Remove from the plan": "Quitar del plan",
  "Since your last save ({date})": "Desde tu última partida guardada ({date})",
  "Nothing notable changed.": "No ha cambiado nada destacable.",
  "Plan unavailable: {error}": "Plan no disponible: {error}",
  "read just now": "leída ahora mismo",
  "read {n} min ago": "leída hace {n} min",
  "read {n} h ago": "leída hace {n} h",
  "The panel could not reach the Chancellor: {error}": "El panel no pudo comunicarse con el Canciller: {error}",
  "New save {name}, reading…": "Nueva partida {name}, leyendo…",
  "New save, reading…": "Nueva partida, leyendo…",
  // panel.js: menu
  "Docked: panel and Claude Desktop on the second screen.": "Acoplado: panel y Claude Desktop en la segunda pantalla.",
  "Docked: game on the left, panel and Claude Desktop on the right.":
    "Acoplado: el juego a la izquierda, el panel y Claude Desktop a la derecha.",
  "Docking…": "Acoplando…",
  "Docked.": "Acoplado.",
  " EU4 is not running; start it in borderless windowed mode.":
    " EU4 no está abierto; ábrelo en modo ventana sin bordes.",
  "Windows are back where they were.": "Las ventanas han vuelto a su sitio.",
  "Drop the selected save on pdx.tools.": "Suelta la partida seleccionada en pdx.tools.",
  "opens or closes this panel over the game.": "abre o cierra este panel sobre el juego.",
  "brings Claude Desktop forward.": "trae Claude Desktop al frente.",
  "API · {spent} of {budget} spent": "API · {spent} de {budget} gastados",
  "API chat on: {model}, up to {cap} a question.": "Chat por API activo: {model}, hasta {cap} por pregunta.",
  // panel.js: war room
  "Regiments": "Regimientos",
  "Infantry": "Infantería",
  "Cavalry": "Caballería",
  "Artillery": "Artillería",
  "Men": "Hombres",
  "Ships": "Barcos",
  "Discipline": "Disciplina",
  "Morale": "Moral",
  "Force": "Fuerza",
  "Your side": "Tu bando",
  "Their side": "Su bando",
  "Force: regiments × strength, what a regiment is worth (discipline, morale, damage, unit power and pips, the best general).":
    "Fuerza: regimientos × potencia, lo que vale un regimiento (disciplina, moral, daño, poder y pips de las unidades, el mejor general).",
  "Country": "País",
  "Inf": "Inf",
  "Cav": "Cab",
  "Art": "Art",
  "Disc.": "Disc.",
  "Tact.": "Tác.",
  "Siege": "Asedio",
  "Trad.": "Trad.",
  "Str.": "Pot.",
  "Sort by this column": "Ordenar por esta columna",
  "Show the first {n}": "Mostrar los {n} primeros",
  "Show all {n}": "Mostrar los {n}",
  "War score {value}": "Puntuación de guerra {value}",
  "Held by your side: {ours} provinces · by theirs: {theirs}. Score from {source}.":
    "En manos de tu bando: {ours} provincias · del suyo: {theirs}. Puntuación: {source}.",
  "Ask for peace now. ": "Pide la paz ya. ",
  "war goal": "objetivo de guerra",
  "The score covers: {names}.": "La puntuación cubre: {names}.",
  "What to do": "Qué hacer",
  "Sieges, in order": "Asedios, por orden",
  "Province": "Provincia",
  "Why": "Por qué",
  "Closest army": "Ejército más cercano",
  "Your side against theirs": "Tu bando contra el suyo",
  "Countries": "Países",
  "War room unavailable: {error}": "Sala de guerra no disponible: {error}",
  "At peace.": "En paz.",
  "Simulate a war": "Simular una guerra",
  "Pick a country to see both sides as they would line up today, your allies and theirs included.": "Elige un país para ver los dos bandos tal como se formarían hoy, con tus aliados y los suyos.",
  "Any country, by name or tag": "Cualquier país, por nombre o etiqueta",
  "Simulate": "Simular",
  "Joins": "Entra",
  "Certain": "Seguro",
  "Likely": "Probable",
  "Possible": "Posible",
  "Unlikely": "Improbable",
  "your rival": "tu rival",
  "rivals you": "te tiene de rival",
  "neighbour": "vecino",
  "Working out who would fight…": "Calculando quién lucharía…",
  "Could not simulate it: {error}": "No se pudo simular: {error}",
  "You against {name}": "Tú contra {name}",
  "Truce until about {date}: declaring now breaks it.": "Tregua hasta aproximadamente {date}: declarar ahora la rompe.",
  "Allies of yours bound to defend them: {names}.": "Aliados tuyos obligados a defenderlo: {names}.",
  "Coalition risk: {level}. They hold {ae} aggressive expansion against you; {count} countries in the world are at 50 or more.": "Riesgo de coalición: {level}. Tiene {ae} de expansión agresiva contra ti; {count} países del mundo están en 50 o más.",
  "low": "bajo",
  "medium": "medio",
  "high": "alto",
  "Tied to both sides, likely to stay out: {names}.": "Ligados a los dos bandos, seguramente se quedarán fuera: {names}.",
  "Expected: who is certain or likely to come": "Lo esperado: quien vendrá seguro o probablemente",
  "Worst case, if every possible defender comes: {regiments} regiments, force {force}.": "Peor caso, si vienen todos los defensores posibles: {regiments} regimientos, fuerza {force}.",
  "Allies answer a call to arms by the game's own factors: trust, attitudes, other wars, truces, debt and distance. Hover a country to see them.": "Los aliados responden a la llamada a las armas según los factores del juego: confianza, actitudes, otras guerras, treguas, deudas y distancia. Pasa el ratón por un país para verlos.",
  // panel.js: roadmap
  "Done": "Hecho",
  "Now": "Ahora",
  "Later": "Después",
  "by {year}": "antes de {year}",
  "late": "con retraso",
  "Marked done by Claude.": "Marcado como hecho por Claude.",
  "Not measured: Claude marks it done when it is.": "Sin medir: Claude lo marca como hecho cuando lo esté.",
  "Claude is drawing up the roadmap… it shows here as soon as it is saved.":
    "Claude está preparando la hoja de ruta… aparecerá aquí en cuanto la guarde.",
  "No roadmap yet. Claude plans the steps from your goals, the missions, the formable nations and where to expand; they show here, measured on every save.":
    "Aún no hay hoja de ruta. Claude planifica los pasos a partir de tus objetivos, las misiones, las naciones formables y dónde expandirte; aparecen aquí, medidos en cada partida guardada.",
  "Draw up a roadmap": "Preparar una hoja de ruta",
  "The request appears in Claude Desktop as if you had typed it.":
    "La petición aparece en Claude Desktop como si la hubieras escrito tú.",
  "Roadmap unavailable: {error}": "Hoja de ruta no disponible: {error}",
  "{done} of {total} steps done · drawn up on {date}": "{done} de {total} pasos hechos · preparada el {date}",
  "Charts unavailable: {error}": "Gráficas no disponibles: {error}",
  // panel.js: API chat
  "Each question is billed to your API key: {model}, effort {effort}, up to {cap} a question. {spent} of {budget} spent so far. It stays on until you switch back or close the app.":
    "Cada pregunta se cobra a tu clave de API: {model}, esfuerzo {effort}, hasta {cap} por pregunta. Llevas {spent} de {budget} gastados. Sigue activo hasta que vuelvas atrás o cierres la aplicación.",
  "API chat on: questions are billed.": "Chat por API activo: las preguntas se cobran.",
  "Back to Claude Desktop.": "De vuelta a Claude Desktop.",
  "Answering…": "Respondiendo…",
  "Thinking…": "Pensando…",
  // panel.js: Claude
  "Start": "Inicio",
  "Decision": "Decisión",
  "Event": "Evento",
  "Reasoning": "Razonamiento",
  "Checked": "Comprobado",
  "Progress": "Progreso",
  "Resumed": "Reanudado",
  "Claude has not played on its own yet.": "Claude aún no ha jugado por su cuenta.",
  "Playing now": "Jugando ahora",
  "Stopped: {reason}": "Parado: {reason}",
  "Goal #{goal}: {text} ({mode} mode).": "Objetivo n.º {goal}: {text} (modo {mode}).",
  " Stopping at its next step…": " Parará en su próximo paso…",
  " Drill: no clicks in the game.": " Simulacro: sin clics en el juego.",
  " Its decisions are in the Claude tab.": " Sus decisiones están en la pestaña Claude.",
  "Claude stopped playing": "Claude ha dejado de jugar",
  "Goal #{goal}: {text}.": "Objetivo n.º {goal}: {text}.",
  "Claude stopped playing: {reason}.": "Claude ha dejado de jugar: {reason}.",
  // charts.js
  "Treasury (ducats)": "Tesoro (ducados)",
  "Income and expenses (a month)": "Ingresos y gastos (al mes)",
  "Manpower (thousands)": "Mano de obra (miles)",
  "Development": "Desarrollo",
  "Countries at 50+ AE": "Países con 50+ de expansión agresiva",
  "Monthly income": "Ingresos mensuales",
  "Income by source (a month)": "Ingresos por origen (al mes)",
  "Recurring expenses (a month)": "Gastos recurrentes (al mes)",
  "One-off spending (a month)": "Gastos puntuales (al mes)",
  "income": "ingresos",
  "expenses": "gastos",
  "one-off": "puntual",
  "One-off spending": "Gastos puntuales",
  "Not enough saves recorded yet.": "Aún no hay suficientes partidas registradas.",
  "Show the numbers as a table": "Ver los números en una tabla",
  "Date": "Fecha",
  "Compare with:": "Comparar con:",
  "Remove": "Quitar",
  "Stop comparing with {name}": "Dejar de comparar con {name}",
  "Back to your rivals": "Volver a tus rivales",
  "your {basis}": "{basis}",
  "Add a country to compare with": "Añadir un país para comparar",
  "Add a country…": "Añadir un país…",
  "No saves recorded yet. Each save the Chancellor reads is added to the campaign journal; `chancellor journal --backfill` can add older ones.":
    "Aún no hay partidas registradas. Cada partida que lee el Canciller se añade al diario de campaña; `chancellor journal --backfill` puede añadir las anteriores.",
  "{n} saves, {first} to {last}. Dots on the time axis mark wars, rulers and provinces; hover a chart to see what happened at each save.":
    "{n} partidas, del {first} al {last}. Los puntos del eje de tiempo marcan guerras, gobernantes y provincias; pasa el ratón por una gráfica para ver qué pasó en cada partida.",
  "Where the money comes from and goes": "De dónde viene el dinero y adónde va",
  "You and the {basis}": "Tú y {basis}",
  "rivals": "tus rivales",
  "great powers": "las grandes potencias",
  "countries you picked": "los países elegidos",
  "cost": "coste",
};

const TABLES = { en: {}, fr: FR, es: ES };
let current = "en";

/** The language in use: "en", "fr" or "es". */
export function language() {
  return current;
}

/** Choose the language; an unknown code falls back to English. */
export function setLanguage(code) {
  current = code in TABLES ? code : "en";
  document.documentElement.lang = current;
}

/** The English text in the language in use, with {name} placeholders filled from vars. */
export function t(text, vars = {}) {
  const found = TABLES[current][text] ?? text;
  return found.replace(/\{(\w+)\}/g, (whole, name) => (name in vars ? String(vars[name]) : whole));
}

/**
 * Translate the page's fixed texts. The English is kept on first use, so the page can
 * switch back and forth: data-i18n (the text), data-i18n-title (title and aria-label)
 * and data-i18n-placeholder.
 */
export function translatePage(root = document) {
  for (const node of root.querySelectorAll("[data-i18n]")) {
    // Only the first text node: a <kbd> beside the text keeps its place.
    const text = [...node.childNodes].find((n) => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
    if (!text) continue;
    node.dataset.i18n ||= text.textContent.trim();
    const spaces = text.textContent.match(/^\s*|\s*$/g);
    text.textContent = `${spaces[0]}${t(node.dataset.i18n)}${spaces[1] ?? ""}`;
  }
  for (const node of root.querySelectorAll("[data-i18n-title]")) {
    node.dataset.i18nTitle ||= node.getAttribute("title") || node.getAttribute("aria-label");
    const text = t(node.dataset.i18nTitle);
    if (node.hasAttribute("title")) node.title = text;
    if (node.hasAttribute("aria-label")) node.setAttribute("aria-label", text);
  }
  for (const node of root.querySelectorAll("[data-i18n-placeholder]")) {
    node.dataset.i18nPlaceholder ||= node.placeholder;
    node.placeholder = t(node.dataset.i18nPlaceholder);
  }
}
