# -*- coding: utf-8 -*-
"""NOVA derin uzay yanıtlarının (deepspace.py) DE/FR/ES/RU çevirileri. Anahtar: İngilizce kalıp, {n} değişken yeri."""

T = {
    # yardım
    "• 'Where is Voyager 1?' · 'Who is DSN talking to?' · 'Latest Webb image' · 'Update NOVA' · 'What did you learn?'": (
        "• „Wo ist Voyager 1?“ · „Mit wem spricht das DSN?“ · „Neuestes Webb-Bild“ · „NOVA aktualisieren“ · „Was hast du gelernt?“",
        "• « Où est Voyager 1 ? » · « Avec qui parle le DSN ? » · « Dernière image de Webb » · « Mets NOVA à jour » · « Qu'as-tu appris ? »",
        "• «¿Dónde está la Voyager 1?» · «¿Con quién habla la DSN?» · «Última imagen del Webb» · «Actualiza a NOVA» · «¿Qué aprendiste?»",
        "• «Где Вояджер-1?» · «С кем сейчас говорит DSN?» · «Последний снимок Уэбба» · «Обнови NOVA» · «Что ты узнала?»"),
    # zaman damgaları
    "({0}, live data, {1})": ("({0}, Live-Daten, {1})", "({0}, données en direct, {1})", "({0}, datos en vivo, {1})",
                              "({0}, данные в реальном времени, {1})"),
    "({0}, bundled snapshot from {1})": ("({0}, mitgelieferter Stand vom {1})", "({0}, instantané intégré du {1})",
                                         "({0}, instantánea incluida del {1})", "({0}, встроенный снимок данных от {1})"),
    "(JPL Horizons, extrapolated to today from the {0} snapshot using its range rate)": (
        "(JPL Horizons, vom Stand {0} mit der Radialgeschwindigkeit auf heute hochgerechnet)",
        "(JPL Horizons, extrapolé à aujourd'hui depuis l'instantané du {0} avec sa vitesse radiale)",
        "(JPL Horizons, extrapolado a hoy desde la instantánea del {0} con su velocidad radial)",
        "(JPL Horizons, пересчитано на сегодня по снимку от {0} с учётом лучевой скорости)"),
    # konum
    "No position data for {0}.": ("Keine Positionsdaten für {0}.", "Pas de données de position pour {0}.",
                                  "No hay datos de posición de {0}.", "Нет данных о положении: {0}."),
    "{0} (launched {1}) is now about {2} km above Earth's surface; {3} au from the Sun. ": (
        "{0} (Start {1}) ist jetzt etwa {2} km über der Erdoberfläche; {3} AE von der Sonne. ",
        "{0} (lancé en {1}) se trouve à environ {2} km au-dessus de la surface terrestre ; à {3} ua du Soleil. ",
        "{0} (lanzado en {1}) está ahora a unos {2} km sobre la superficie terrestre; a {3} ua del Sol. ",
        "{0} (запуск {1}) сейчас примерно в {2} км над поверхностью Земли; до Солнца {3} а. е. "),
    "{0} (launched {1}) is now {2} km from Earth; {3} au from the Sun. ": (
        "{0} (Start {1}) ist jetzt {2} km von der Erde entfernt; {3} AE von der Sonne. ",
        "{0} (lancé en {1}) est actuellement à {2} km de la Terre ; à {3} ua du Soleil. ",
        "{0} (lanzado en {1}) está ahora a {2} km de la Tierra; a {3} ua del Sol. ",
        "{0} (запуск {1}) сейчас в {2} км от Земли; до Солнца {3} а. е. "),
    "{0} (launched {1}) is now {2} au ({3} billion km) from Earth; {4} au from the Sun. ": (
        "{0} (Start {1}) ist jetzt {2} AE ({3} Milliarden km) von der Erde entfernt; {4} AE von der Sonne. ",
        "{0} (lancé en {1}) est actuellement à {2} ua ({3} milliards de km) de la Terre ; à {4} ua du Soleil. ",
        "{0} (lanzado en {1}) está ahora a {2} ua ({3} mil millones de km) de la Tierra; a {4} ua del Sol. ",
        "{0} (запуск {1}) сейчас в {2} а. е. ({3} млрд км) от Земли; до Солнца {4} а. е. "),
    "{0} (launched {1}) is now {2} au ({3} million km) from Earth; {4} au from the Sun. ": (
        "{0} (Start {1}) ist jetzt {2} AE ({3} Millionen km) von der Erde entfernt; {4} AE von der Sonne. ",
        "{0} (lancé en {1}) est actuellement à {2} ua ({3} millions de km) de la Terre ; à {4} ua du Soleil. ",
        "{0} (lanzado en {1}) está ahora a {2} ua ({3} millones de km) de la Tierra; a {4} ua del Sol. ",
        "{0} (запуск {1}) сейчас в {2} а. е. ({3} млн км) от Земли; до Солнца {4} а. е. "),
    "Its signal takes {0} to reach Earth. ": ("Sein Signal braucht {0} bis zur Erde. ", "Son signal met {0} à atteindre la Terre. ",
                                              "Su señal tarda {0} en llegar a la Tierra. ", "Её сигнал идёт до Земли {0}. "),
    "It is receding from the Sun at {0} km/s. ": ("Es entfernt sich mit {0} km/s von der Sonne. ", "Il s'éloigne du Soleil à {0} km/s. ",
                                                  "Se aleja del Sol a {0} km/s. ", "Удаляется от Солнца со скоростью {0} км/с. "),
    "It is approaching the Sun at {0} km/s. ": ("Es nähert sich der Sonne mit {0} km/s. ", "Il se rapproche du Soleil à {0} km/s. ",
                                                "Se acerca al Sol a {0} km/s. ", "Приближается к Солнцу со скоростью {0} км/с. "),
    "Right now the DSN {0} {1} antenna is talking to it, data rate {2}. ": (
        "Gerade spricht die DSN-Antenne {1} in {0} mit ihm, Datenrate {2}. ", "En ce moment, l'antenne {1} du DSN à {0} communique avec lui, débit {2}. ",
        "Ahora mismo la antena {1} de la DSN en {0} se comunica con ella, velocidad de datos {2}. ",
        "Сейчас с ним на связи антенна DSN {1} ({0}), скорость передачи {2}. "),
    "Right now the DSN {0} {1} antenna is talking to it. ": (
        "Gerade spricht die DSN-Antenne {1} in {0} mit ihm. ", "En ce moment, l'antenne {1} du DSN à {0} communique avec lui. ",
        "Ahora mismo la antena {1} de la DSN en {0} se comunica con ella. ", "Сейчас с ним на связи антенна DSN {1} ({0}). "),
    # DSN
    "No spacecraft links in the DSN data right now. ": ("In den DSN-Daten gibt es gerade keine Verbindung zu Raumsonden. ",
                                                        "Aucune liaison avec un engin dans les données du DSN pour l'instant. ",
                                                        "Ahora no hay enlaces con naves en los datos de la DSN. ",
                                                        "Сейчас в данных DSN нет сеансов связи с аппаратами. "),
    "NASA's Deep Space Network is in contact with {0} spacecraft. ": (
        "Das Deep Space Network der NASA hat gerade Kontakt zu {0} Raumfahrzeugen. ", "Le réseau Deep Space de la NASA est en contact avec {0} engins. ",
        "La Red de Espacio Profundo de la NASA está en contacto con {0} naves. ", "Сеть дальней космической связи NASA сейчас на связи с {0} аппаратами. "),
    "Farthest: {0}, round-trip light time {1}. ": ("Am weitesten entfernt: {0}, Signal hin und zurück {1}. ",
                                                   "Le plus lointain : {0}, aller-retour du signal {1}. ",
                                                   "La más lejana: {0}, ida y vuelta de la señal {1}. ",
                                                   "Самый далёкий: {0}, сигнал туда и обратно идёт {1}. "),
    "Fastest downlink: {0} at {1}. ": ("Schnellste Datenübertragung: {0} mit {1}. ", "Liaison descendante la plus rapide : {0} à {1}. ",
                                       "Enlace de bajada más rápido: {0} a {1}. ", "Самый быстрый канал: {0}, {1}. "),
    # görüntüler
    "{0}: newest image “{1}” ({2}). ": ("{0}: neuestes Bild „{1}“ ({2}). ", "{0} : image la plus récente « {1} » ({2}). ",
                                       "{0}: imagen más reciente «{1}» ({2}). ", "{0}: новейший снимок «{1}» ({2}). "),
    "Before that: ": ("Davor: ", "Avant : ", "Antes: ", "До этого: "),
    "No telescope image data.": ("Keine Teleskopbilddaten.", "Pas de données d'images de télescope.", "No hay datos de imágenes de telescopio.",
                                 "Нет данных о снимках телескопов."),
    " Images are on PROGRAM > DEEP SPACE.": (" Die Bilder findest du unter PROGRAMM > TIEFER WELTRAUM.",
                                             " Les images sont dans PROGRAMME > ESPACE LOINTAIN.",
                                             " Las imágenes están en PROGRAMA > ESPACIO PROFUNDO.",
                                             " Снимки — в разделе ПРОГРАММА > ДАЛЬНИЙ КОСМОС."),
    # genel bakış
    "No probe data.": ("Keine Sondendaten.", "Pas de données de sondes.", "No hay datos de sondas.", "Нет данных о зондах."),
    "The {0} spacecraft I follow and their distance from Earth: ": (
        "Die {0} Raumfahrzeuge, die ich verfolge, und ihre Entfernung zur Erde: ", "Les {0} engins que je suis et leur distance à la Terre : ",
        "Las {0} naves que sigo y su distancia a la Tierra: ", "{0} аппаратов, за которыми я слежу, и их расстояние до Земли: "),
    # bilgi defteri
    "{0}: {1} AU from Earth, light time {2}": ("{0}: {1} AE von der Erde, Lichtlaufzeit {2}", "{0} : à {1} ua de la Terre, temps-lumière {2}",
                                               "{0}: a {1} ua de la Tierra, tiempo luz {2}", "{0}: {1} а. е. от Земли, время света {2}"),
    "DSN links ({0}): {1}": ("DSN-Verbindungen ({0}): {1}", "Liaisons DSN ({0}) : {1}", "Enlaces de la DSN ({0}): {1}", "Связь DSN ({0}): {1}"),
    "New Webb image: {0} ({1})": ("Neues Webb-Bild: {0} ({1})", "Nouvelle image de Webb : {0} ({1})", "Nueva imagen del Webb: {0} ({1})",
                                  "Новый снимок Уэбба: {0} ({1})"),
    "New Hubble image: {0} ({1})": ("Neues Hubble-Bild: {0} ({1})", "Nouvelle image de Hubble : {0} ({1})", "Nueva imagen del Hubble: {0} ({1})",
                                    "Новый снимок Хаббла: {0} ({1})"),
    "My notebook holds {0} facts; no new or changed data since the last transfer. Sources are refreshing in the background; ask again shortly.": (
        "In meinem Notizbuch stehen {0} Fakten; seit der letzten Übertragung kamen keine neuen oder geänderten Daten. Die Quellen werden im Hintergrund aktualisiert, frag gleich noch einmal.",
        "Mon carnet contient {0} faits ; aucune donnée nouvelle ou modifiée depuis le dernier transfert. Les sources se mettent à jour en arrière-plan, redemande-moi bientôt.",
        "Mi cuaderno tiene {0} datos; no llegaron datos nuevos ni cambiados desde la última transferencia. Las fuentes se actualizan en segundo plano; pregunta de nuevo en un momento.",
        "В моём блокноте {0} фактов; с последней передачи новых или изменённых данных нет. Источники обновляются в фоне — спроси чуть позже."),
    "I processed the incoming data and learned {0} new facts (+{1} research points): ": (
        "Ich habe die eingehenden Daten verarbeitet und {0} neue Fakten gelernt (+{1} Forschungspunkte): ",
        "J'ai traité les données reçues et appris {0} nouveaux faits (+{1} points de recherche) : ",
        "Procesé los datos entrantes y aprendí {0} datos nuevos (+{1} puntos de investigación): ",
        "Я обработала поступившие данные и узнала {0} новых фактов (+{1} очков исследований): "),
    "I processed the incoming data and learned {0} new facts: ": (
        "Ich habe die eingehenden Daten verarbeitet und {0} neue Fakten gelernt: ", "J'ai traité les données reçues et appris {0} nouveaux faits : ",
        "Procesé los datos entrantes y aprendí {0} datos nuevos: ", "Я обработала поступившие данные и узнала {0} новых фактов: "),
    " My notebook now holds {0} facts.": (" In meinem Notizbuch stehen jetzt {0} Fakten.", " Mon carnet contient maintenant {0} faits.",
                                          " Mi cuaderno ya tiene {0} datos.", " Теперь в моём блокноте {0} фактов."),
    "Nothing has been transferred from probes and telescopes yet. Say 'update NOVA' or press 'SEND TO NOVA' on PROGRAM > DEEP SPACE.": (
        "Von Sonden und Teleskopen wurde noch nichts übertragen. Sag „NOVA aktualisieren“ oder drück „NOVA'YA AKTAR“ unter PROGRAMM > TIEFER WELTRAUM.",
        "Rien n'a encore été transféré depuis les sondes et télescopes. Dis « mets NOVA à jour » ou appuie sur « NOVA'YA AKTAR » dans PROGRAMME > ESPACE LOINTAIN.",
        "Aún no se ha transferido nada de sondas y telescopios. Di «actualiza a NOVA» o pulsa «NOVA'YA AKTAR» en PROGRAMA > ESPACIO PROFUNDO.",
        "С зондов и телескопов ещё ничего не передано. Скажи «обнови NOVA» или нажми «NOVA'YA AKTAR» в разделе ПРОГРАММА > ДАЛЬНИЙ КОСМОС."),
    "What I learned most recently: ": ("Zuletzt gelernt: ", "Ce que j'ai appris récemment : ", "Lo último que aprendí: ",
                                       "Что я узнала недавно: "),
    "{0} facts in total.": ("Insgesamt {0} Fakten.", "{0} faits au total.", "{0} datos en total.", "Всего фактов: {0}."),
    # araç bilgileri
    "In interstellar space since 2012; the most distant human-made object.": (
        "Seit 2012 im interstellaren Raum; das am weitesten entfernte von Menschen gebaute Objekt.",
        "Dans l'espace interstellaire depuis 2012 ; l'objet fabriqué par l'homme le plus lointain.",
        "En el espacio interestelar desde 2012; el objeto fabricado por humanos más lejano.",
        "С 2012 года в межзвёздном пространстве; самый далёкий созданный человеком объект."),
    "The only probe to visit all four giant planets; entered interstellar space in 2018.": (
        "Die einzige Sonde, die alle vier Riesenplaneten besucht hat; seit 2018 im interstellaren Raum.",
        "La seule sonde à avoir visité les quatre planètes géantes ; entrée dans l'espace interstellaire en 2018.",
        "La única sonda que visitó los cuatro planetas gigantes; entró en el espacio interestelar en 2018.",
        "Единственный зонд, посетивший все четыре планеты-гиганта; в 2018 году вышел в межзвёздное пространство."),
    "Flew past Pluto in 2015 and Arrokoth in 2019.": ("Flog 2015 an Pluto und 2019 an Arrokoth vorbei.",
                                                      "A survolé Pluton en 2015 et Arrokoth en 2019.",
                                                      "Sobrevoló Plutón en 2015 y Arrokoth en 2019.",
                                                      "Пролетел мимо Плутона в 2015 году и Аррокота в 2019-м."),
    "The closest any spacecraft has come to the Sun; it flies through the solar corona.": (
        "Kein Raumfahrzeug kam der Sonne näher; sie fliegt durch die Sonnenkorona.",
        "L'engin qui s'est le plus approché du Soleil ; il traverse la couronne solaire.",
        "La nave que más se ha acercado al Sol; atraviesa la corona solar.",
        "Ни один аппарат не подходил к Солнцу ближе; он пролетает сквозь солнечную корону."),
    "In orbit around Jupiter since 2016.": ("Seit 2016 in einer Umlaufbahn um Jupiter.", "En orbite autour de Jupiter depuis 2016.",
                                            "En órbita alrededor de Júpiter desde 2016.", "На орбите Юпитера с 2016 года."),
    "At the Sun-Earth L2 point; 6.5 m gold-coated mirror, infrared.": (
        "Am Sonne-Erde-Punkt L2; 6,5 m großer vergoldeter Spiegel, Infrarot.", "Au point L2 Soleil-Terre ; miroir doré de 6,5 m, infrarouge.",
        "En el punto L2 Sol-Tierra; espejo dorado de 6,5 m, infrarrojo.", "В точке L2 системы Солнце–Земля; позолоченное зеркало 6,5 м, инфракрасный диапазон."),
    "In low Earth orbit; 2.4 m mirror, visible and ultraviolet.": (
        "Im niedrigen Erdorbit; 2,4-m-Spiegel, sichtbares und ultraviolettes Licht.", "En orbite terrestre basse ; miroir de 2,4 m, visible et ultraviolet.",
        "En órbita terrestre baja; espejo de 2,4 m, visible y ultravioleta.", "На низкой околоземной орбите; зеркало 2,4 м, видимый и ультрафиолетовый свет."),
    "On its way to Jupiter's icy moon Europa.": ("Unterwegs zum eisigen Jupitermond Europa.", "En route vers Europe, la lune glacée de Jupiter.",
                                                 "En camino a Europa, la luna helada de Júpiter.", "Летит к ледяному спутнику Юпитера Европе."),
    "On its way to the metal-rich asteroid 16 Psyche.": ("Unterwegs zum metallreichen Asteroiden 16 Psyche.", "En route vers l'astéroïde métallique 16 Psyché.",
                                                         "En camino al asteroide metálico 16 Psique.", "Летит к богатому металлом астероиду 16 Психея."),
    "On its way to Jupiter's Trojan asteroids.": ("Unterwegs zu den Trojaner-Asteroiden des Jupiter.", "En route vers les astéroïdes troyens de Jupiter.",
                                                  "En camino a los asteroides troyanos de Júpiter.", "Летит к троянским астероидам Юпитера."),
    "ESA's mission to Jupiter and its icy moons.": ("Die ESA-Mission zu Jupiter und seinen Eismonden.", "La mission de l'ESA vers Jupiter et ses lunes glacées.",
                                                    "La misión de la ESA a Júpiter y sus lunas heladas.", "Миссия ЕКА к Юпитеру и его ледяным спутникам."),
    "The ESA/JAXA mission to Mercury.": ("Die Merkur-Mission von ESA und JAXA.", "La mission ESA/JAXA vers Mercure.",
                                         "La misión de la ESA y la JAXA a Mercurio.", "Миссия ЕКА и JAXA к Меркурию."),
    "In orbit around Mars since 2006; HiRISE camera.": ("Seit 2006 in einer Umlaufbahn um den Mars; HiRISE-Kamera.",
                                                        "En orbite autour de Mars depuis 2006 ; caméra HiRISE.",
                                                        "En órbita alrededor de Marte desde 2006; cámara HiRISE.",
                                                        "На орбите Марса с 2006 года; камера HiRISE."),
    "OSIRIS-REx, which returned the Bennu sample; now heading for asteroid Apophis.": (
        "OSIRIS-REx, die die Bennu-Probe zurückbrachte; jetzt unterwegs zum Asteroiden Apophis.",
        "OSIRIS-REx, qui a rapporté l'échantillon de Bennu ; en route vers l'astéroïde Apophis.",
        "OSIRIS-REx, que trajo la muestra de Bennu; ahora rumbo al asteroide Apofis.",
        "OSIRIS-REx, доставивший образец с Бенну; теперь летит к астероиду Апофис."),
}
