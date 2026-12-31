(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root){
    root.TCCV9ProductionShell=api;
    if(root.document){
      const start=()=>{
        if(root.__TCC_V9_SHELL__?.pending||root.__TCC_V9_SHELL__?.ready)return;
        api.install(root).catch(err=>{
          const marker=root.__TCC_V9_SHELL__||{};
          marker.pending=false;marker.ready=false;marker.error=String(err?.message||err);
          root.__TCC_V9_SHELL__=marker;
          console.error('[TCC V9 shell] install failed',err);
        });
      };
      if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});
      else root.setTimeout(start,0);
    }
  }
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const text=v=>String(v==null?'':v).trim();
  const num=v=>{if(v==null||String(v).trim()==='')return null;const n=Number(v);return Number.isFinite(n)?n:null;};
  const pricedItem=item=>Boolean(item&&item.comparable!==false&&item.result?.complete===true&&num(item.total)!=null);
  const pricedBest=evaluation=>pricedItem(evaluation?.best)?evaluation.best:null;
  const floorPower=v=>{const n=num(v);return n==null?null:Math.round(n*100)/100;};
  const unverifiedFranceDcPower=(station,kind,power)=>text(station?.countryCode).toUpperCase()==='FR'&&text(kind).toUpperCase()==='DC'&&num(power)>1000;
  // No car socket gives more than 47 kW in alternating current: such a figure belongs to the direct current plug, or is wrong.
  const unverifiedAcPower=(kind,power)=>text(kind).toUpperCase()==='AC'&&num(power)>47;
  const powerLabel=(kind,power)=>unverifiedAcPower(kind,power)?'AC, puissance à vérifier':String(power).replace('.',',')+' kW '+kind;
  function guardUnverifiedPowerOffers(station,kind,power,offers){
    if(!unverifiedFranceDcPower(station,kind,power))return offers;
    return(offers||[]).map(offer=>({...offer,metadata:{...offer.metadata,incompletePricingReason:'irve_dc_nominal_power_unverified'}}));
  }
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const cleanStationLabel=value=>text(value).replace(/\s+/gu,' ');
  const sourceDateLabel=value=>{
    const raw=text(value),iso=/^(\d{4})-(\d{2})-(\d{2})(?:T.*)?$/u.exec(raw);
    return iso?iso[3]+'/'+iso[2]+'/'+iso[1]:raw;
  };
  function catalogueDateCaption(station){
    const sources=station?.provenance||[];
    const dated=sources.find(row=>/^(?:prepared:)?(?:FR:irve_static|france-national)$/u.test(text(row.sourceId||row.id))&&(row.sourceRetrievedAt||row.generatedAt))
      ||sources.find(row=>row.sourceRetrievedAt||row.generatedAt);
    return dated?'Catalogue daté du '+sourceDateLabel(dated.sourceRetrievedAt||dated.generatedAt):'';
  }
  // Verified place labels for this review. Presentation only: nothing here is a
  // station alias for matching, a network change, or evidence of tariff coverage.
  const reviewedPlaceNames=new Map([
    ['tcc:fc150928fe8440476ab55db1ed2c4526edfa6d147fe24669bad891415fa3242b','Carrefour Fécamp'],
    ['tcc:a6c7a28972cf5553eb2831f7906114cf7c759573b102e475c16557bcf66cc314','ibis budget Fécamp'],
    ['tcc:3d75efd2b1992a7bf5609f2d1934975c451a3c3af7acf26df045cb276ff5ab13','Lidl Saint-Léonard'],
    ['tcc:57f3ff3dbba5233c0ae148314d28d4cdeb2eb08868cf46e493562845f004fc6f','ALDI Sainte-Foy-lès-Lyon · Général de Gaulle'],
    ['tcc:ea924ee43b673dac1256cff76d11ea61de7fa41f5fc6f271de666cafe4f78b1f','ALDI Sainte-Foy-lès-Lyon · Commandant Charcot'],
    ['tcc:6178c30c1371c856cd1c4287b972b1db32f6efed8d942cdf705a4169d76d234f','E.Leclerc Fécamp'],
    ['tcc:1b293a47c67d3541a8158d8a19bd075305103952c2e9550a02a9c1fd6558c5c3','E.Leclerc Fécamp'],
    ['tcc:bd08268934b20eb69578a6c90a7a6702a073eecabc032eb5c235de458c856a58','E.Leclerc Fécamp'],
    ['tcc:1e5787ec700bd049c20c23be75703975fa0823129f7422e8050e051403a98ff7','McDonald’s Fécamp'],
    ['tcc:5edddc440a515bca22dbc6312318de7caa04747ea28154410e3e6fa581339d99','ibis budget Fécamp'],
    ['tcc:f9111bb21a278e8b736beaa0f94f3e46d229aebe6e5d63b8e2527f96326ced8c','ibis budget Fécamp']
  ]);
  // These are reviewed aliases in the French catalogue, never a global prefix
  // equivalence. Suppress only when the preferred card is also in the result,
  // the retained EVSEs account for the entire alias, and it has no offer.
  const carrefour='tcc:fc150928fe8440476ab55db1ed2c4526edfa6d147fe24669bad891415fa3242b';
  const ibis='tcc:a6c7a28972cf5553eb2831f7906114cf7c759573b102e475c16557bcf66cc314';
  const ibisSiteIds=new Set([
    'tcc:5edddc440a515bca22dbc6312318de7caa04747ea28154410e3e6fa581339d99',
    'tcc:f9111bb21a278e8b736beaa0f94f3e46d229aebe6e5d63b8e2527f96326ced8c'
  ]);
  // Access exceptions reviewed against exact national points (IRVE 05/12),
  // replayed on the production witness. No keyword-based blanket removal.
  // These holds do not rewrite source rows, tariffs, or physical status.
  const accessFold=value=>text(value).normalize('NFD').replace(/\p{M}/gu,'').toUpperCase().replace(/[^A-Z0-9]+/gu,' ').trim();
  const accessRef=value=>accessFold(value).replace(/ /gu,'');
  const reviewedPublicAccess=[
    ["FRVIRE238321","VIRTA",["Rue de Belle Vue Fives, 59000 Lille"],["FRVIRE238321"],"non_public_declared"],
    ["FRVIRE238322","VIRTA",["Rue de Belle Vue Fives, 59000 Lille"],["FRVIRE238322"],"non_public_declared"],
    ["FRVIRE238323","VIRTA",["Rue de Belle Vue Fives, 59000 Lille"],["FRVIRE238323"],"non_public_declared"],
    ["FRVIRE238324","VIRTA",["Rue de Belle Vue Fives, 59000 Lille"],["FRVIRE238324"],"non_public_declared"],
    ["FRBE3P29057002A1","BOUYGUES ENERGIES & SERVICES",["Rue du Skoën, 29940 La Forêt-Fouesnant, 29057"],["FRBE3E290570021","FRBE3E290570022"],"public_access_unconfirmed"],
    ["FRBE3P29057002A2","BOUYGUES ENERGIES & SERVICES",["Rue des Ateliers, 29940 La Forêt-Fouesnant, 29057"],["FRBE3E290570023","FRBE3E290570024"],"public_access_unconfirmed"],
    ["FROTHPSENT44611","IZIVIA",["15 BIS AVENUE DU CENTRE 78280 GUYANCOURT"],["FROTHESENT44611"],"public_access_unconfirmed"],
    ["FROTHPSENT44621","IZIVIA",["15 BIS AVENUE DU CENTRE 78280 GUYANCOURT"],["FROTHESENT44621"],"public_access_unconfirmed"],
    ["FROTHPSENT44631","IZIVIA",["15 BIS AVENUE DU CENTRE 78280 GUYANCOURT"],["FROTHESENT44631"],"public_access_unconfirmed"],
    ["FROTHPSENT44641","IZIVIA",["15 BIS AVENUE DU CENTRE 78280 GUYANCOURT"],["FROTHESENT44641"],"public_access_unconfirmed"],
    ["FRVIRE156970","VIRTA",["1 impasse du Palais, 37000 Tours"],["FRVIRE156970"],"public_access_unconfirmed"],
    ["FRVIRE156971","VIRTA",["1 impasse du Palais, 37000 Tours"],["FRVIRE156971"],"public_access_unconfirmed"],
    ["FRVIRE156974","VIRTA",["1 impasse du Palais, 37000 Tours"],["FRVIRE156974"],"public_access_unconfirmed"],
    ["FRVIRE156975","VIRTA",["1 impasse du Palais, 37000 Tours"],["FRVIRE156975"],"public_access_unconfirmed"],
    ["FRVIRE156976","VIRTA",["1 impasse du Palais, 37000 Tours"],["FRVIRE156976"],"public_access_unconfirmed"],
    ["FRVIRE156977","VIRTA",["1 impasse du Palais, 37000 Tours"],["FRVIRE156977"],"public_access_unconfirmed"]
  ];
  const reviewedAccessByPoint=new Map();
  for(const [id,operator,addresses,points,decision] of reviewedPublicAccess){
    const row={id,operator:accessRef(operator),addresses:addresses.map(accessRef),points:new Set(points),decision};
    for(const point of points)reviewedAccessByPoint.set(point,row);
  }
  function hasReviewedPublicAccessHold(station){
    if(station?.countryCode!=='FR')return false;
    const points=station.evses||[];
    const candidateKeys=evse=>[evse.officialEvseId,evse.sourceEvseId,...(evse.pdcIds||[])].filter(Boolean).map(accessRef);
    const row=points.length?candidateKeys(points[0]).map(id=>reviewedAccessByPoint.get(id)).find(Boolean):null;
    if(!row||![station.physicalOperator?.id,station.physicalOperator?.name].some(op=>accessRef(op)===row.operator)||
       !row.addresses.includes(accessRef(station.address)))return false;
    // Never hide a newly mixed station on the strength of one restricted point.
    return points.every(evse=>{
      const refs=candidateKeys(evse);
      return refs.length&&refs.every(id=>row.points.has(id));
    });
  }
  const reviewedCatalogueAliases=new Map([
    ['tcc:9b113cb493f52405cda4d54933f6865d47b224bad46fec7c1a5e15fe946d51f9',[carrefour,/^FRALLEGO(900\d{4})$/u,/^FREVCE(900\d{4})$/u,8]],
    ['tcc:df3179d43f03c2a76cd3f4fbb52be8092e5338a616d39b17eb07918599f48350',[ibis,/^FR5GSE(1000085939[123])$/u,/^FRGSPE(1000085939[123])$/u,null]],
    ['tcc:e271381d8bfa02ffaac56b3fecae0d1ad2a5bb5c887e4b4a59a3e50e362177b8',[ibis,/^FR5GSE(1234595642[12])$/u,/^FRGSPE(1234595642[12])$/u,2]],
    ...[...ibisSiteIds].map(id=>[id,[ibis,/^FRGSPP(1234595642[12])$/u,/^FRGSPE(1234595642[12])$/u,1]])
  ]);
  function reviewedCatalogueSites(rows){
    const stations=new Map(rows.map(row=>[row.station.id,row.station])), suppressed=new Set();
    const keys=(station,pattern)=>(station?.evses||[]).map(evse=>pattern.exec(evse.officialEvseId||'')?.[1]);
    for(const [id,[keep,from,to,exactCount]] of reviewedCatalogueAliases){
      const alias=stations.get(id),retained=stations.get(keep);
      if(!alias||!retained||alias.countryCode!=='FR'||retained.countryCode!=='FR'||alias.offers?.length||
         alias.physicalOperator?.id!==retained.physicalOperator?.id)continue;
      const incoming=keys(alias,from),present=new Set(keys(retained,to).filter(Boolean));
      if(incoming.length&&(!exactCount||exactCount===incoming.length)&&new Set(incoming).size===incoming.length&&
         incoming.every(k=>k&&present.has(k)))suppressed.add(id);
    }
    return suppressed;
  }
  function technicalStationLabel(label,station){
    if(!label||/^(?:[-–—]+|n\/?a|unknown|unnamed|inconnu(?:e)?|non renseigné(?:e)?|null|undefined|(?:station|borne|charging station)(?: de recharge)?(?:[ #._-]*\d+)?)$/iu.test(label))return true;
    if([station?.id,station?.canonicalId,station?.sourceStationId,station?.stationId]
      .some(id=>id!=null&&cleanStationLabel(id).toLowerCase()===label.toLowerCase()))return true;
    if(/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/iu.test(label)||/^\d+$/u.test(label))return true;
    if(/^[A-Z]{2}[:*][A-Z0-9*:_-]{4,}$/iu.test(label)||/^[A-Z]{2}[*:][A-Z0-9]{3}\/\d{6,}$/iu.test(label))return true;
    if(/\/(?=[a-z]*\d)(?=\d*[a-z])[\da-z]{10,}$/iu.test(label)||/^freshmile france\/[\da-z]+$/iu.test(label))return true;  // « Freshmile France/58cab98e76bd3 »: a register key, not a place.
    return /^[A-Z0-9_-]{8,}$/iu.test(label)&&/[a-z]/iu.test(label)&&/\d/u.test(label);
  }
  // Places the general public cannot use, read from the station's own name and
  // address in every country. A name that says « public » or « clients » wins; a
  // legal form alone (BV, GmbH, SRL) proves nothing. Tariffs play no part here.
  const closedNegation=/\b(?:NOT|NICHT|KEIN|KEINE|KEINER|KEINEN|NON|NIET|NO|PAS)(?: (?:AVAILABLE|OPEN|FREI|OUVERTE?|ACCESSIBLE|AU|TO|THE|IN|FOR|DE))* (?:PUBLIC|PUBLIEK|OPENBAAR|OPENBARE|PUBLICO|PUBBLICO|ZUGANGLICH|OFFENTLICH(?:E|ER|ES|EN)?)\b/;
  const openWords=/\b(?:PUBLICS?|PUBLIQUES?|PUBLIEKE?|OPENBAAR|OPENBARE|(?:HALB)?OE?FFENTLICH(?:E|ER|ES|EN)?|PUBLICO|PUBBLICO|OUVERTE? A TOUS|CLIENTS?|CLIENTELE|CLIENTES|CLIENTI|KUNDEN(?:PARKPLATZ|PARKPLATZE)?|KLANTEN?|KLANT|CUSTOMERS?)\b/;
  const falseClosed=/\b(?:HOPITAL PRIVEE?|CLINIQUE PRIVEE?|(?:SAINT|ST|SAN|SANT) PRIVAT|COLIS PRIVE|(?:VIA|VIALE|VICOLO|STRADA|CORSO|PIAZZA|LARGO) PRIVAT[AO]|\w+ PRIVATA$|(?:FUNDACION?|FUNDACIO|ESCUELA|UNIVERSIDAD|CLINICA|HOSPITAL) PRIVAD[AO]|PRIVATE HOSPITAL|HIGUERON PRIVE|STOCK FARM|GARAGE O STOCK|TEST DRIVE|(?:STAFF|PERSONNEL|INTERN) (?:TRAINING|HOUSE HOTEL))\b/g;
  const closedPrivate=[
    /\b(?:PRIVEE?S?|PRIVAT|PRIVATE[RSN]?|PRIVATPARKPLATZ|PRIVATPARKPLATZE|PRIVAD[AO]S?|PRIVAT[AO]|RESTRICTED ACCESS|ACCESS RESTRICTED|PERMIT HOLDERS)\b/,
    /\b(?:PERSONEEL|PERSONEELSPARKING|PERSONEELSPARKEERPLAATS|PERSONEELSDIENST|PERSONEELSZIJDE|PERSONEELSINGANG|MEDEWERKERS?|WERKNEMERS?|WERKNEMERSPARKING|STAFF|EMPLOYEES?|EMPLOYEE?S|SALARIES|COLLABORATEURS|PERSONNEL|MITARBEITER(?:IN|INNEN|PARKPLATZ|PARKPLATZE|PLATZ|PARKHAUS|PARKING|LADESTATION)?|MITABEITER|MITARBEITENDE|MITARBEITERPARKPLATZEN|INTERN(?:ER|ES)?|DIPENDENTI|EMPLEADOS|TRABAJADORES|CONTRATISTAS|FUHRPARK|WAGENPARK|BEWONERS)\b/,
    /^(?:\w+ )?STOCK\b(?! (?:EXCHANGE|ROAD|LANE|STREET|HILL))|\bSTOCK LOCATIE\b|\b(?:TEST|TESTS|TESTING|TESTSTATION|TESTLADESTATION|DEMO|DUMMY)\b/,
    /\b(?:PRIVATE|PUBLIC) AT HOME\b|\bTHUIS\b(?! INTERIEUR)|\bSTROOHM HOME\b/
  ];
  const closedCompany=[
    /\b(?:CNPE|CENTRALE NUCLEAIRE|REFINERIA|REFINERY|RAFFINERIE|RAFFINADERIJ|PETROCHEMICALS?|OLEFINS|AIRSIDE|FABRICA DE|STABILIMENTO|WERKSGELANDE|WERKSTOR|MANUFACTURING|PRODUCTIEHAL|BETRIEBSGELANDE|BEDRIJFSTERREIN)\b/,
    /(?<!\b(?:E|O|S|EV|GAS)) ?\bWERK (?:\d{1,3}|I{1,3}|IV|V)\b/,
    /\bUSINES?\b(?! (?:CENTER|MODE|A GAZ))/,
    /\b(?:HQ|HEADQUARTERS?|HEAD OFFICE|HOOFDKANTOOR|HOOFDZETEL|HAUPTVERWALTUNG|KANTOOR|KANTOREN|KANTOORGEBOUW|BUROGEBAUDE|VERWALTUNGSGEBAUDE|SIEGE)\b/,
    /\bOFFICES?\b/,/\bOFICINAS?\b/,/\bFACTORY\b/,
    /\b(?:LOGISTICS?|LOGISTIEK|LOGISTIK|LOGISTIKZENTRUM|LOGISTIKCAMPUS|LOGISTIQUE|LOGISTICO|WAREHOUSE|DISTRIBUTIECENTRUM|DISTRIBUTION CENTRE|MAGAZIJN|WERKPLAATS|LAGERHALLE|BETRIEBSHOF|BAUHOF)\b/,
    /\b(?:DEPOT|ENTREPOT|WERKSTATT|WERKSTATTPARKPLATZ)\b/,
    // Reviewed corporate and industrial sites whose own name is the only clue.
    /\b(?:BASF|MBDA|EUROCONTROL|UMICORE|PFIZER|TAKEDA|CARGILL|CATERPILLAR|KATOEN NATIE|AGRISTO|CLAREBOUT|MYDIBEL|VANDEWIELE|BEKAERTDESLEE|PURATOS|ALPRO|DANONE|MONDELEZ|ALSTOM|BILFINGER|INDAVER|JSR MICRO|ROUSSELOT NEW|ASHLAND|ORGANON|BELGIAN PORK GROUP|VPK PAPER|DEVOTEAM|EY (?:DIEGEM|GENT)|EIFFAGE|DRYLOCK|PROTHYA|BALTIMORE AIRCOIL|HERAEUS|BAYER ANTWERPEN|DELHAIZE DELIVERY CENTER|VO BELPAIRE|BULK TERMINALS|ASML|ROYAL IHC|HEESEN YACHTS|SCHEEPSBOUW|WEBASTO|APM TERMINALS|IMPALA TERMINAL|CENTURY ALUMINUM|NOVARTIS|IDORSIA|HAMILTON (?:BONADUZ|DOMAT)|TRUMPF LASER|AESCULAP|W B BRAUN|KFW BANKENGRUPPE|MITSUBISHI ELECTRIC|MAN ENERGY SOLUTIONS|SEUR)\b/,
    // Whole groups without any public shop, wherever the site: factories, offices, laboratories, platforms.
    /(?<!\b(?:RUE|AVENUE|AV|BOULEVARD|BD|ALLEE|PLACE|QUAI) )\b(?:SAFRAN|STELIA|DELOITTE|MANITOWOC|SPHEREA|CLARKE ENERGY|FLEURY MICHON|PIERRE FABRE|ATELIERS DE FITILIEU|TECHNICENTRE|ESRF|GXO|KUEHNE NAGEL|DACHSER|DHL|FAURECIA|LIEBHERR|ESSILOR|MAHLE ELECTRONICS|SYNGENTA|LANXESS|COVESTRO|THYSSENKRUPP|LINDE (?:ENGINEERING|GAS|MATERIAL HANDLING)|MIELE (?:GT|OE|MOLLEM)|ZF (?:KOBLENZ|HANNOVER|FRIEDRICHSHAFEN)|KARCHER SE|JOHN ?DEERE|PWC|DSM (?:NUTRITIONAL|FIRMENICH)|ROBERT BOSCH BEZOEKERSPARKING|ANDREAS STIHL|FRIESLANDCAMPINA|SIEMENS (?:DERBIGUM|ZUG|CERNIER)|HEINEKEN BROUWERIJ|JOHNSON CONTROLS|JOHNSON JOHNSON|VEOLIA POLYMERS|ERNST YOUNG|IBM NEDERLAND|SOMFY NEDERLAND|MALVERN PANALYTICAL|GIVAUDAN|DOW TERNEUZEN|AIR LIQUIDE|TELEPERFORMANCE|AXA VERSICHERUNGEN|NESTLE (?:RIVE REINE|RELLER|ENTRE2VILLES))\b/,
    /^AIRBUS\b/,/(?:^|\bEMOBILITY )XPO\b/,/\bFIRMEN ?PARKPLATZ\b/,/^SS ?\d PLACE \d{3}\b/
  ];
  const companyForm=/\b(?:NV|N V|BV|B V|BVBA|SPRL|SRL|SA|SAS|SARL|AG|GMBH|KG|LTD|SL|S L)\b/;
  const companyActivity=/\b(?:INDUSTRIES|BETONINDUSTRIE|PACKAGING|VERPAKKING(?:EN)?|CONSTRUCTION|CONSTRUCT|KONSTRUKT|BOUWBEDRIJF|CHEMIE|CHEMICALS?|KUNSTSTOFFEN|PLASTICS|SOVAPLASTICS|STEEL|METALLBAU|STAHLBAU|MASCHINENBAU|MASCHINEN|BLECHTECHNIK|ENGINEERING|ENGINEERED|ELECTRONICS|AUTOMATION|BIOSTOOM|MASTERBULK|CARGO|CONTAINER|TRANSPORT|PHARMACEUTICALS?)\b/;
  // Town halls, tourist offices, post offices, shops and inns carry the same words.
  const openVenue=/\b(?:TOURIS\w*|TURIS\w*|NOTARIAL\w*|POST(?:AL)?|COUNCIL|COUNTY|CIVIC|GOVERNMENT|LOCAL|LOCALITY|AREA|TOLL|HOUSING|HOTEL|MOTEL|RESORT|RESTAURANT|BRASSERIE|OUTLET|MALL|SHOPPING|CC|CENTRO COMERCIAL|MAIRIE|MUNICIPAL\w*|COMMUNAL\w*|COMMUNAUT\w*|INTERCOMMUNAL\w*|AGGLO\w*|DEPARTEMENT\w*|ADMINISTRATIF|GEMEENTE|GEMEINDE\w*|STADT|MUSEUM|MUSEE|KIRCHE|EGLISE|UNIVERSIT\w*|SPORTS?|STADIUM|STADE|OFFICE D[EU]|L OFFICE|TOP OFFICE|OFFICE PARTNER|OFFICE GMBH|GENERAL OFFICES|MANUFACTURING (?:PARK|CENTRE)|ADVENTURE|VOGELPARK|CAMPING|MAISON DE L ?ENERGIE|CD ?\d+|SDE\w*|SYDEV|SIED\w*|CCPA|EX SIEGE|LIGUE|CARREFOUR|LIDL|ALDI (?!\w+ CENTRE)|INTERMARCHE|E LECLERC|BRICO DEPOT|ELECTRO DEPOT|LE DEPOT|ENTREPOT D[EU]|PRIMEURS|DEPOT (?:ROAD|STREET|LANE)|CLIMBING|BUREAU VALLEE|SERVICE FACTORY|THI FACTORY|CLOUD FACTORY|EXPEDITION FACTORY|VIKING FACTORY)\b/;
  function closedPlace(name,address,operator){
    const text=name.replace(/\b(?:RUE|IMPASSE|CHEMIN|ROUTE|AVENUE|PLACE|QUAI|BOULEVARD|ALLEE) (?:DE |DES |DU |DE LA )?(?:L )?(?:USINES?|ENTREPOTS?|DEPOT|SIEGE)\b/g,' ').replace(falseClosed,' ');
    if(closedNegation.test(text))return 'restricted';
    if(openWords.test(text))return '';
    if(closedPrivate.some(pattern=>pattern.test(text)))return 'restricted';
    if(openVenue.test(text))return '';
    // A national register often repeats the operator as the station name: its
    // trade then says nothing about the place itself.
    if(closedCompany.some(pattern=>pattern.test(text))||
       name!==operator&&companyForm.test(text)&&companyActivity.test(text)||
       /^AUDI AG\b/.test(text)&&/\b(?:TOR \d+|PARKHAUS|[TNP]\d{2}A?)\b/.test(address)||
       // Mercedes-Benz plants: « W010 … » with the plant code in the address.
       /^W0\d\d /.test(text)&&/\b0\d\d \d{4}\b/.test(address))return 'industrial';
    return '';
  }
  // Opening hours, a roaming price and PMR parking never establish public entry.
  function siteAccess(station){
    const access=station?.access||{},code=access.siteAccess;
    const name=accessFold(station?.name),address=accessFold(station?.address);
    const venue=name.replace(/\b(?:RUE|IMPASSE|CHEMIN|ROUTE|AVENUE|PLACE|QUAI|BOULEVARD) (?:DE |DES |DU |DE LA )?(?:L )?USINE\b/g,'');
    const restrictions=new Set((Array.isArray(access.parkingRestrictions)?access.parkingRestrictions:[]).map(accessFold));
    if(hasReviewedPublicAccessHold(station))return 'reviewed';
    if(code==='restricted'||access.publicAccess===false||/^(PRIVATE|STAFF ONLY|EMPLOYEES ONLY|RESIDENTS ONLY)$/.test(accessFold(access.kind))||
      /\b(STAFF ONLY|EMPLOYEES ONLY|RESIDENTS ONLY|FLEET ONLY|NOT OPEN TO THE PUBLIC|NON OUVERT(?:E|ES|S)? AU PUBLIC|INTERDIT AU PUBLIC|RESERVE\w* (?:AU PERSONNEL|AUX SALARIES|AUX EMPLOYES|AUX RESIDENTS)(?!.*\bCLIENT)|SOLO (?:DIPENDENTI|EMPLEADOS)|NUR (?:FUR )?MITARBEITER|ALLEEN (?:VOOR )?PERSONEEL)\b/.test(name))return 'restricted';
    const closed=closedPlace(name,address,accessFold(station.physicalOperator?.name));
    if(closed)return closed;
    if(/\b(SAFRAN NACELLES|AIRBUS|THALES|DASSAULT AVIATION|SAFRAN AIRCRAFT ENGINES|SAFRAN LANDING SYSTEMS)\b/.test(name)&&
      /\b(PARK|PARKING|PK|PORTE|NAVETTE|ENTREE|USINE|SITE|POWERED BY)\b/.test(name+' '+address))return 'industrial';
    if(/\b(SITE INDUSTRIEL|MITARBEITERPARKPLATZ|WERKSGELANDE|PERSONEELSPARKING|STAFF CAR PARK|EMPLOYEE PARKING|PARKING (?:DU )?(?:PERSONNEL|SALARIES|ENTREPRISE|PRIVE)|PRIVATE (?:CAR PARK|PARKING)|APARCAMIENTO PRIVADO|PARCHEGGIO PRIVATO|BEDRIJVENTERREIN|DEPOT BUS|FLOTTES? INTERNES?)\b/.test(venue)||
       /^(?:USINE|SITE INDUSTRIEL|PARKING PRIVE|PRIVATE PARKING|PARKING DU PERSONNEL)\b/.test(address)||access.parkingType==='ON_DRIVEWAY')return 'check';
    if(code==='mixed')return 'mixed';
    if(code==='customers'||restrictions.has('CUSTOMERS')||/\b(CUSTOMERS ONLY|GUESTS ONLY|CLIENTELE UNIQUEMENT|RESERVE\w* A LA CLIENTELE|SOLO CLIENTES|NUR FUR KUNDEN|ALLEEN VOOR KLANTEN)\b/.test(name))return 'customers';
    if(code==='conditional'||restrictions.has('PERMIT'))return 'conditional';
    if(restrictions.has('DISABLED'))return 'pmr';
    if(code==='open'||access.kind==='public'||access.kind==='public-network')return 'declared';
    if(/\b(HOTEL|MOTEL|RESORT|GASTHOF|ALBERGO|AUBERGE|CAMPING|RESTAURANT|SUPERMARCHE|ALDI|LIDL|CARREFOUR|SUPERMARKET|E LECLERC|KAUFLAND|TESCO|IKEA|MERCADONA|INTERMARCHE|KFC|BURGER KING|MC ?DONALD S|IBIS|NOVOTEL|MERCURE|HOLIDAY INN)\b/.test(name+' '+accessFold(station.physicalOperator?.name)))return 'host';
    return 'unknown';
  }
  const accessNotes={
    declared:'Accès déclaré libre · horaires et conditions sur place à vérifier',
    conditional:'Accès sous conditions · vérifier les modalités avant le départ',
    customers:'Parking réservé à la clientèle · vérifier les conditions',
    mixed:'Conditions différentes ou incomplètes selon la prise · vérifier sur place',
    pmr:'Stationnement PMR · vérifier les places autorisées',
    host:'Accès à confirmer auprès de l’établissement',
    unknown:'Accès grand public non renseigné',
    industrial:'Site d’entreprise ou industriel · accès grand public non confirmé',
    check:'Accès à vérifier · parking potentiellement réservé',
    restricted:'Accès restreint',reviewed:'Accès grand public non validé'
  };
  // Declared opening hours, read at the local time of the place. Sunday is day 0. Nothing declared, or nothing clear: null.
  const WEEK=7*1440,WEEKDAYS=['dimanche','lundi','mardi','mercredi','jeudi','vendredi','samedi'];
  const clockMinutes=value=>{const m=/^(\d{1,2}):(\d{2})/.exec(text(value));return m?Number(m[1])*60+Number(m[2]):null;};
  const clockLabel=minutes=>String(Math.floor(minutes%1440/60)).padStart(2,'0')+':'+String(Math.round(minutes%60)).padStart(2,'0');
  // What the driver typed, on the clock of the place.
  function arrivalOf(input){
    if(!input?.date||clockMinutes(input.time)==null)return null;
    const stay=(Date.parse(input.disconnectAt)-Date.parse(input.startAt))/60000,end=clockMinutes(input.time)+stay;
    return{date:input.date,time:text(input.time).slice(0,5),...(stay>0?{stayMinutes:Math.round(stay),unplug:clockLabel(end)}:{})};
  }
  // Tesla writes one range a day, Monday first, and the end of the day 23:59; "more" holds the hours after midnight.
  function weeklyAccess(access){
    if(!access||access.kind||!access.days||typeof access.limited!=='boolean')return access;
    const entries=Object.entries(access.days);
    if(entries.length!==7||entries.some(([,slot])=>typeof slot?.open!=='boolean'))return access;
    const end=clock=>clock==='23:59'?'24:00':clock;
    return{kind:'weekly',limited:access.limited,days:Object.fromEntries(entries.map(([d,slot])=>[(Number(d)+1)%7,
      !access.limited?[['00:00','24:00']]:slot.open?[[slot.start,end(slot.end)],...(slot.more||[]).map(([a,b])=>[a,end(b)])].sort():[]]))};
  }
  function openingAt(station,arrival){
    const access=weeklyAccess(station?.access),time=clockMinutes(arrival?.time),day=new Date(text(arrival?.date)+'T12:00:00Z').getUTCDay();
    if(!access||time==null||!Number.isInteger(day))return null;
    const oneDay=access.kind==='ocpi';
    if(oneDay?access.date!==arrival.date:access.kind!=='weekly')return null;
    const given=oneDay?(access.intervals||[]).map(([a,b])=>[day,a,b]):Object.entries(access.days||{}).flatMap(([d,list])=>list.map(([a,b])=>[Number(d),a,b]));
    if(!given.length&&!oneDay)return null;
    const spans=[];
    for(const [d,a,b] of given.map(([d,a,b])=>[d,clockMinutes(a),clockMinutes(b)]).sort((x,y)=>x[0]-y[0]||x[1]-y[1])){
      if(a==null||b==null||b<=a)return null;
      const last=spans[spans.length-1],from=d*1440+a,to=d*1440+b;
      if(last&&from<=last[1])last[1]=Math.max(last[1],to);else spans.push([from,to]);
    }
    const today=given.filter(([d])=>d===day).map(([,a,b])=>text(a)+'–'+text(b)).join(', ')||'fermé';
    if(oneDay&&access.limited===false||spans.length===1&&spans[0][1]-spans[0][0]===WEEK)return{whole:true};
    const at=day*1440+time,inside=spans.find(([from,to])=>at>=from&&at<to);
    if(inside){
      let end=inside[1];
      // Saturday midnight goes on with Sunday; a single known day says nothing about the next one.
      if(end===WEEK&&spans[0][0]===0)end=WEEK+spans[0][1];
      if(oneDay&&end===(day+1)*1440)return{today,open:true};
      return{today,open:true,closesIn:end-at,closes:end%WEEK};
    }
    const next=oneDay?spans.find(([from])=>from>at)?.[0]:spans.map(([from])=>from).sort((a,b)=>(a-at+WEEK)%WEEK-(b-at+WEEK)%WEEK)[0];
    return{today,closed:true,...(next==null?{}:{opens:next})};
  }
  // Same day: the hour alone; another day: its name too.
  const momentLabel=(minutes,day)=>{
    const at=Math.floor(minutes/1440)%7,midnight=minutes%1440===0,named=midnight?(at+6)%7:at;
    return(named===day?'':WEEKDAYS[named]+' ')+(midnight?'24:00':clockLabel(minutes));
  };
  function openingLines(station,arrival,chargingMinutes=null){
    const found=openingAt(station,arrival),day=new Date(text(arrival?.date)+'T12:00:00Z').getUTCDay();
    if(!found)return arrival?.date&&['FR','IT','NL','LU','PT'].includes(station?.countryCode)?[['unknown','Horaires non précisés']]:[];
    if(found.whole)return[['open','Ouvert 24 h/24 selon l’opérateur']];
    const hours=['hours','Horaires déclarés le '+WEEKDAYS[day]+' : '+found.today];
    if(found.closed)return[['closed','Fermé à ton arrivée'+(found.opens==null?'':' · ouvre '+(Math.floor(found.opens/1440)===day&&found.opens>day*1440+clockMinutes(arrival.time)?'à ':WEEKDAYS[Math.floor(found.opens/1440)]+' à ')+clockLabel(found.opens))],hours];
    const lines=[['open',found.closes==null?'Ouvert à ton arrivée':'Ouvert jusqu’à '+momentLabel(found.closes||WEEK,day)]];
    if(found.closesIn!=null&&chargingMinutes>found.closesIn)lines.push(['closing','Ferme avant la fin de la charge']);
    else if(found.closesIn!=null&&arrival.stayMinutes>found.closesIn)lines.push(['closing','Ferme avant ton débranchement ('+arrival.unplug+')']);
    return[...lines,hours];
  }
  // Closed when the driver arrives: kept, after every other station.
  function openFirst(rows,arrival){
    const closed=new Set(rows.filter(row=>openingAt(row.station,arrival)?.closed===true));
    return closed.size?[...rows.filter(row=>!closed.has(row)),...closed]:rows;
  }
  function openingHtml(card,arrival){
    const lines=station=>openingLines(station,arrival,num(card.bestChoice?.row?.plan?.chargingMinutes));
    const own=lines(card.bestChoice?.station||card.station),all=(card.variants||[]).map(row=>JSON.stringify(lines(row.station)));
    const colors={closed:'#ff9b8f',closing:'#ffc46b',open:'#9be28f'};
    if(!own.length)return'';
    return'<div class="small v9-opening-line">'+own.map(([kind,label])=>'<span class="v9-opening" data-v9-opening="'+kind+'"'+(colors[kind]?' style="font-weight:700;color:'+colors[kind]+'"':'')+'>'+esc(label)+'</span>').join(' · ')+
      (new Set(all).size>1?' · <span class="v9-opening">Horaires différents selon les bornes de ce lieu</span>':'')+'</div>';
  }
  const hostBrands=[
    [/^ALDI\b/,'ALDI'],[/^LIDL\b/,'Lidl'],[/^(?:E )?LECLERC\b/,'E.Leclerc'],
    [/^CARREFOUR(?: MARKET)?\b/,'Carrefour'],[/^INTERMARCHE\b/,'Intermarché'],
    [/^AUCHAN\b/,'Auchan'],[/^KAUFLAND\b/,'Kaufland'],[/^MERCADONA\b/,'Mercadona'],
    [/^TESCO\b/,'Tesco'],[/^IKEA\b/,'IKEA'],[/^DECATHLON\b/,'Decathlon'],
    [/^MC ?DONALD S?\b|^MCDONALDS\b/,'McDonald’s'],[/^BURGER KING\b/,'Burger King'],[/^KFC\b/,'KFC'],
    [/^IBIS BUDGET\b/,'ibis budget'],[/^IBIS STYLES\b/,'ibis Styles'],[/^IBIS\b/,'ibis'],
    [/^NOVOTEL\b/,'Novotel'],[/^HOLIDAY INN\b/,'Holiday Inn'],[/^B B HOTELS?\b/,'B&B HOTEL']
  ];
  function placeLabel(station,name,street,technical){
    const address=cleanStationLabel(station.address);
    if(!address||!station.countryCode)return '';
    const raw=accessFold(name);
    const title=s=>s===s.toUpperCase()?s.toLocaleLowerCase('fr').replace(/(^|[\s'’-])\p{L}/gu,c=>c.toUpperCase()):s;
    const hosts=[station.physicalOperator?.name,station.networkBrand].map(accessFold);
    const brand=hostBrands.find(([pattern])=>hosts.some(h=>pattern.test(h)))?.[1];
    const named=street.split(/\s+[–-]\s+(?=\d+ |rue |avenue |route )/iu)[0];
    const poi=/^(?:HOTEL|RESTAURANT|GARE (?:DE|DU|DES|SNCF|TGV)|BAHNHOF|RAILWAY STATION|ESTACION DE TREN|STAZIONE FERROVIARIA|CENTRE COMMERCIAL|CENTRO COMERCIAL|SUPERMARCHE|AEROPORT|CAMPING|HOPITAL)\b/.test(accessFold(named))||
      hostBrands.some(([pattern])=>pattern.test(accessFold(named)));
    const parts=address.split(',').map(p=>p.trim()).filter(Boolean);
    technical=technical||/^Freshmile France\/[a-z\d_-]+$/iu.test(name);
    let locality='';
    if(station.countryCode==='FR'){
      const after=address.match(/\b\d{5}[ ,]+([^,]+)(?:,|$)/u)?.[1]?.trim();
      locality=after&&!/^(?:France|\d+)$/iu.test(after)?after:
        address.match(/,\s*([^,\d]+?)\s+\d{5}(?: France)?(?:,|$)/iu)?.[1]||'';
    }else if(station.countryCode==='DE'&&parts.length>1)locality=parts.at(-1);
    else if(station.countryCode==='GB')locality=parts[1]||'';
    if(!/\p{L}/u.test(locality))locality='';
    const short=technical||!name||raw===accessFold(locality)&&!!locality||hosts.includes(raw)||/^(?:PARKING|STATION|BORNE|PARKPLATZ|CAR PARK)(?: \d+)?$/.test(raw);
    if(poi&&short&&named.length<=85&&!/\b(?:RUE|AVENUE|ROUTE|BOULEVARD)\b/.test(accessFold(named))){
      return named+(locality&&!accessFold(named).includes(accessFold(locality))?' · '+title(locality):'');
    }
    if(!brand||raw.includes(accessFold(brand))||brand==='E.Leclerc'&&/\bLECLERC\b/.test(raw)||/\b(?:LOGISTIQUE|LOGISTICS|WAREHOUSE|ENTREPOT|SIEGE SOCIAL)\b/.test(raw))return '';
    if(!short&&(!hosts[0]||!hostBrands.some(([pattern])=>pattern.test(hosts[0]))))return '';
    const road=(/^\d+$/.test(street)&&parts[1]?street+' '+parts[1]:street).replace(/\s+\d{5}\b.*$/u,'').trim();
    const town=technical||hosts.includes(raw)?locality:name;
    const label=brand+(town&&!accessFold(town).includes(accessFold(brand))?' '+title(town):'');
    return label+(road&&!accessFold(town).includes(accessFold(road))&&!accessFold(road).includes(accessFold(brand))?' · '+road:'');
  }
  // --- Names as people read them. Display only: matching, filters and prices keep the source text. ---
  const networkNames=[
    [/^IBERDROLA BP PULSE$/,'Iberdrola | bp pulse'],[/^(?:BP PULSE|BP EUROPA)\b/,'bp pulse'],[/^CHARGE ?POINT\b/,'ChargePoint'],[/^TOTAL ?ENERGIES\b/,'TotalEnergies'],
    [/^IZIVIA FAST$/,'IZIVIA Fast'],[/^IZIVIA\b/,'IZIVIA'],[/^BOUYGUES ENERGIES(?: ET)? SERVICES\b/,'Bouygues Energies & Services'],
    [/^FRESHMILE\b/,'Freshmile'],[/^50 ?FIVE\b/,'50five'],[/^EASY ?CHARGE$/,'Easy Charge'],[/^CITEOS\b/,'Citeos'],[/^POWER ?DOT\b/,'Powerdot'],
    [/^LIDL\b/,'Lidl'],[/^ALDI SUD\b/,'ALDI SÜD'],[/^ALDI NORD\b/,'ALDI Nord'],[/^ALDI\b/,'ALDI'],[/^E LECLERC\b/,'E.Leclerc'],[/^KAUFLAND\b/,'Kaufland'],
    [/^(?:CENTROS COMERCIALES )?CARREFOUR\b/,'Carrefour'],[/^SPIE CITYNETWORKS\b/,'SPIE CityNetworks'],[/^DRIVECO\b/,'Driveco'],[/^E TOTEM\b/,'e-Totem'],
    [/^ENGIE VIANEO\b/,'ENGIE Vianeo'],[/^ALLEGO\b/,'Allego'],[/^ELECTRA(?: ITALIA)?$/,'Electra'],[/^STATIONS E$/,'Stations-e'],
    [/^REVEO\b/,'Révéo'],[/^GROUPE INDIGO$/,'Indigo'],[/^QWELLO\b/,'Qwello'],[/^(?:NW )?IECHARGE$/,'IECharge'],[/^(?:E FLUX BY )?ROAD$/,'E-Flux by Road'],
    [/^IONITY\b/,'IONITY'],[/^ATLANTE\b/,'Atlante'],[/^UBITRICITY\b/,'ubitricity'],[/^ZUNDER\b/,'Zunder'],[/^ERANOVUM\b/,'Eranovum'],[/^FASTNED\b/,'Fastned'],
    [/^IBERDROLA\b/,'Iberdrola'],[/^ENDESA X WAY\b/,'Endesa X Way'],[/^REPSOL\b/,'Repsol'],[/^GALP\b/,'Galp'],[/^ENEL X WAY\b/,'Enel X Way'],
    [/^A2A\b/,'A2A'],[/^REPOWER VENDITA\b/,'Repower'],[/^PLENITUDE\b/,'Plenitude'],[/^EWIVA\b/,'Ewiva'],[/^NEOGY\b/,'Neogy'],[/^FREE TO X\b/,'Free To X'],
    [/^ENBW MOBILITY\b/,'EnBW mobility+'],[/^REEV\b/,'reev'],[/^WIRELANE\b/,'Wirelane'],[/^E ON DRIVE\b/,'E.ON Drive'],[/^SHELL DEUTSCHLAND\b/,'Shell'],
    [/^PORSCHE SALES MARKETPLACE\b/,'Porsche'],[/^ELECTROMAPS\b/,'Electromaps'],[/^GREENFLUX\b/,'GreenFlux'],[/^MOBIVE\b/,'Mobive'],[/^WAAT SAS$/,'WAAT'],
    [/^2 AM0001 SMOYS$/,'SMOYS'],[/^SPBR1$/,'eborn'],[/^CHARGE ?FACILE$/,'Charge Facile'],[/^ZE WATT$/,'Ze-Watt'],[/^BORNE ELEC FR$/,'Borne-elec.fr'],[/^LUMI IN$/,'Lumi’in'],
    [/^N ERGIE\b/,'N-ERGIE'],[/^ELECTRO MOB$/,'Electro-Mob'],[/^PARCHEGGI ITALIA\b/,'Parcheggi Italia'],[/^(?:AUTRE|UNKNOWN)$/,'']
  ];
  const legalTail=new RegExp('(?<!&)(?:^|[\\s,]+)(?:'+[
    '(?:g?GmbH|mbH|AG|SE|UG|Stiftung|[Aa]ktiengesellschaft)?\\s*(?:&|und|u\\.)\\s*Co\\.?\\s*(?:KGaA|K[Gg]|oHG|OHG)',
    'g?G[Mm][Bb][Hh]','m\\.?b\\.?H\\.?','AG','KGaA','KG','oHG','OHG','e\\.?\\s?K(?:fm|fr)?\\.?','e\\.?\\s?V\\.?','e\\.?G\\.?','e?GbR','GBR','UG(?:\\s*\\(haftungsbeschränkt\\))?',
    '\\(?Einzel(?:unternehmen|unternehmer|firma)\\)?','A[öd]ö?R','Aktiengesellschaft','SE','SASU?','S\\.A\\.S\\.?U?\\.?','SARL','S\\.A\\.R\\.L\\.?','SA','S\\.A\\.?',
    'S\\.?[Rr]\\.?[Ll]\\.?S?','s\\.?r\\.?l\\.?s?','S\\.?[Pp]\\.?[Aa]\\.?','spa','S\\.?L\\.?U?\\.?','S[Ll]\\.','S\\.?A\\.?U\\.?','B\\.?V\\.?','N\\.V\\.?','NV','L[Tt][Dd]\\.?','LIMITED|Limited','L[Dd][Aa]\\.?',
    'S[Bb]','(?:S\\.?B\\.? )?a [Ss]ocio [Uu]nico','[Ss]ociet(?:à|a) [Bb]enefit','SOCIET(?:À|A) BENEFIT'
  ].join('|')+')\\s*$','u');
  const countryTail=/(?<!(?:\b(?:de|di|do|da|of|the|en|in|et|and|und|y|e)|&))[\s,(]+(?:France|España|Espana|Spain|Iberia|Italia|Italy|Austria|Deutschland|Germany|Nederland|Netherlands|Benelux|Belgium|Belgique|Portugal|Suisse|Schweiz|Luxembourg)\)?$/iu;
  const articles=new Set(['la','le','les','el','los','las']);
  const smallWords=new Set('de du des d l et en sur sous lès lez aux au à a di del della delle dei degli da do dos das e y i und der die das den dem zum zur am im bei von the of op ter ten van par pour chez con por para ma'.split(' '));
  const shortWords=new Set('rue sud est aix dax pau gex apt mer pré lac bas puy val roc via san são bis bel bon mas pic col mur lys gué ile île nid zug weg alt neu hof tor see ost bad ria rio río sol mar pol vic riu don gat car air hub cap eau vie roi bar art st ste rd ave new old one big inn low mob bus web os dow'.split(' '));
  const keptWords=new Set('IKEA ENGIE IZIVIA IONITY ALDI EDEKA SPIE SNCF RATP EDF INSA INRA INRAE ENSAM UTBM CARF SIEGE SDEHG SMEG SDEA SYADEN SDEG SIEA SIEL SIED SIEML SYDEC SYDED SYDELA SDESM EMEL EMAYA DATS UGAP EHPAD CAPEB ADEME AFPA NEOMA EPFL REWE DEKRA TÜV ADAC AGSM CSIC AAIE IQEQ'.split(' '));
  const wordForms={TOTALENERGIES:'TotalEnergies',CHARGEPOINT:'ChargePoint',INTERMARCHE:'Intermarché',MARCHE:'Marché'};
  const lowered=value=>/\p{Ll}/u.test(value.replace(/(?<=\d ?)k(?:W|VA)h?\b/gu,''));
  function readableWords(value){
    let first=true,before='';
    return value.replace(/[\p{L}\p{M}\d]+/gu,(word,at)=>{
      const ahead=value.slice(0,at),behind=value.slice(at+word.length);
      const start=first||/(?:[-–|·:(/]\s+|[(|·/])$/u.test(ahead),lower=word.toLocaleLowerCase('fr'),title=lower.charAt(0).toLocaleUpperCase('fr')+lower.slice(1),previous=before;
      first=false;before=lower;
      if(/^\p{Lu}{5,}\d{1,2}$/u.test(word))return title;
      if(/\d/u.test(word)||keptWords.has(word)||ahead.endsWith('(')&&behind.startsWith(')')&&word.length<8)return word;
      if(word.length===1){
        if(/^['’]/u.test(behind))return start?word:lower;
        return smallWords.has(lower)&&!start&&lower!=='i'&&/\p{L}{2} $/u.test(ahead)&&/^ \p{L}{3}/u.test(behind)?lower:word;
      }
      if(articles.has(lower))return start||!(smallWords.has(previous)||/-$/u.test(ahead)&&/^-/u.test(behind))?title:lower;
      if(smallWords.has(lower))return start?title:lower;
      if(wordForms[word])return wordForms[word];
      if(word.length<4)return shortWords.has(lower)?title:word;
      return /[AEIOUYÀ-ÖØ-Ý]/u.test(word)?title:word;
    });
  }
  // « PLACE DE LA MAIRIE » reads « Place de la Mairie »; a part already in lower case is left as written.
  function readableCase(value,place=false){
    if(!/\p{Lu}{4}/u.test(value)||!place&&/^\S{1,4}$/u.test(value))return value;
    if(!lowered(value))return readableWords(value);
    return value.split(/(\s+[-–|·]\s+|,\s+)/u).map((part,index)=>index%2||lowered(part)||!/\p{Lu}{4}/u.test(part)||!/\s/u.test(part)&&part.length<7?part:readableWords(part)).join('');
  }
  const entities={amp:'&',quot:'"',apos:"'",lt:'<',gt:'>',nbsp:' '};
  // « StraÃŸe »: accents saved twice by a source. Undone only where the letters decode cleanly.
  const windows1252='€\u0081‚ƒ„…†‡ˆ‰Š‹Œ\u008dŽ\u008f\u0090‘’“”•–—˜™š›œ\u009džŸ';
  const repairedAccents=value=>!/[ÃÂ][^\x00-\x7f]/u.test(value)?value:value.replace(/[^\x00-\x7f]{2,}/gu,run=>{
    for(let i=0;i<3&&/^[ÃÂÅ]/u.test(run);i++){
      const bytes=[...run].map(c=>{const at=windows1252.indexOf(c);return at>=0?128+at:c.codePointAt(0);});
      if(bytes.some(b=>b>255))break;
      try{run=new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(bytes));}catch{break;}
    }
    return run;
  });
  const plainText=value=>repairedAccents(cleanStationLabel(value)).replace(/_x000D_/gu,' ').replace(/&(?:#0*(\d{2,5})|(amp|quot|apos|lt|gt|nbsp));/gu,(whole,code,name)=>name?entities[name]:String.fromCodePoint(Number(code)))
    .replace(/\bundefined(?: undefined)*\b/gu,' ').replace(/\s+/gu,' ').trim();
  const shownOperators=new Map();
  function operatorDisplayName(value){
    const source=text(value);
    if(shownOperators.has(source))return shownOperators.get(source);
    let name=plainText(source).replace(/\s*\|\s*[A-Z]{2}[*:][A-Z0-9]{3}\s*$/iu,'').replace(/(?:\s+[-–.]+)+\s*$|^["'\s]+(?=\p{L})|["\s]+$/gu,'').trim();
    const known=networkNames.find(([pattern])=>pattern.test(accessFold(name)));
    if(known)name=known[1];
    else{
      name=name.replace(/^(?:SASU?|SARL|EURL)\s+(?=\S*\p{L}{3})/u,'').replace(/_/gu,' ').replace(/\b([\p{L}]{4,})(?:\s+\1\b)+/giu,'$1');
      const enough=x=>/\p{L}{2}|\p{L}[&.]\p{L}|\d/u.test(x)&&!/(?:&|\b(?:und|et|and|de|di|der|für))$/iu.test(x);
      for(let i=0;i<4;i++){const shorter=name.replace(i<3?legalTail:countryTail,'').replace(/[\s,\-–&]+$/u,'');if(shorter===name){if(i<2)i=2;continue;}if(!enough(shorter))break;name=shorter;}
      name=readableCase(name);
    }
    if(shownOperators.size>4000)shownOperators.clear();
    shownOperators.set(source,name);
    return name;
  }
  // « Tohmo/<key> »: the register writes a network name, then its own key. The key is not a place.
  function registerNetwork(name,operator){
    const found=/^(.{2,60}?)\/([^\s/][^\s]*)$/u.exec(name);if(!found)return null;
    const key=found[2],coded=/\|\s*[A-Z]{2}[*:][A-Z0-9]{3}\s*$/iu.test(operator);
    if(!coded&&!/[\da-f]{8}-[\da-f]{4}-/iu.test(key)&&!/^(?=[a-z]*\d)(?=\d*[a-z])[\da-z]{10,}$/iu.test(key)&&!/^\d{5,}$/u.test(key)&&!/^freshmile france\//iu.test(name))return null;
    return /^[A-Z]{2}[*:][A-Z0-9]{3}$/iu.test(found[1])?'':operatorDisplayName(found[1].replace(/\s+-\s+bornes (?:op[ée]rateur|publiques)$/iu,''));
  }
  // A post number after the operator's own name says nothing about the place.
  const postCode=/^(?:(?:[A-Z] )?[A-Z]{2,3}[ -])?(?=\S*\d)(?:[A-Z]{0,4}[-_.]?\d{4,}[\d.\-_/]*|[A-Z]{1,4}\d{1,4}|[\da-f]{8}-[\da-f-]{27})$/u;
  const bareCode=name=>/^(?=\S*\d)(?!\d+\p{Ll})[\p{L}\d./#_*-]{2,}(?:\([A-Z]{2,5}\))?$/u.test(name)&&!(name.match(/\p{L}{4,}/gu)||[]).some(word=>/[aeiouyà-öø-ý]/iu.test(word));
  function readablePlaceName(source,operator,label){
    let name=plainText(source);
    name=name.replace(/^\|(\S+)\|\s*[-–]?\s*/u,'$1 - ').replace(/^(?:\[[A-Z][A-Z -]{1,12}\]\s*)+(?=\S)/u,'')
      .replace(/(?:\s*[-–|·,]\s*|\s+)\(?[A-Z]{2}[*][A-Z0-9]{3}[*][A-Z0-9*_-]+\)?$/iu,'').replace(/\s*[-–]\s*Eichrecht$/iu,'').trim();
    const raw=plainText(operator).replace(/\s*\|\s*[A-Z]{2}[*:][A-Z0-9]{3}\s*$/iu,'');
    for(const own of [...new Set([raw,label])].filter(x=>x.length>1)){
      if(name.toLowerCase().slice(0,own.length)!==own.toLowerCase())continue;
      const rest=name.slice(own.length),joined=/^\s*[-–·|:]\s+(.+)$/u.exec(rest)||/^\s+[-–·|:]\s*(.+)$/u.exec(rest);
      const after=(joined?.[1]||(/^\s/u.test(rest)?rest:'')).trim().replace(/^(?:GmbH|SASU?|SARL|S\.?A\.?|B\.?V\.?|AG)\s+(?=\p{L})/u,''),plain=/^\s/u.test(rest)?rest.trim():rest.replace(/^-/u,'');
      if(postCode.test(joined?.[1]||plain))return'';
      if(after&&label&&accessFold(after).startsWith(accessFold(label)+' ')){name=after;break;}
      if(joined){name=label&&label!==raw||/–/u.test(rest.slice(0,3))?(label||raw)+' · '+readableCase(after):name;break;}
      if(after&&label){const written=name.slice(0,own.length);name=(accessFold(label)===accessFold(own)&&lowered(written)?written:label)+' '+readableCase(after);break;}
    }
    name=name.replace(/^(.{4,60}?)(?:\s*[-–:|])?\s+\1(?=$|[\s\-–:|,])/iu,'$1');
    if(!/\s/u.test(name)&&(name.match(/_/gu)||[]).length>1&&/\d/u.test(name))return'';
    if(/^DE_VGRD_|^DE_[^\s]+_\d{5}/u.test(name))return'';
    if(name.includes('_')&&!/\p{Lu}/u.test(name))name=name.toLocaleUpperCase('fr');
    name=name.replace(/_/gu,' ').replace(/\s+/gu,' ').replace(/^[\s\-–|,:·/]+|[\s\-–|,:·/([]+$/gu,'');
    return readableCase(name,true);
  }
  // The register's own words, wherever the card shows something else.
  function registerWording(station){
    const name=cleanStationLabel(station?.name),operator=cleanStationLabel(station?.physicalOperator?.name);
    return [name&&name!==stationDisplayName(station)?'Nom au registre : '+name:'',operator&&operator!==operatorDisplayName(operator)?'Opérateur au registre : '+operator:'']
      .filter(Boolean).map(line=>'<div class="small">'+esc(line)+'</div>').join('');
  }
  function stationDisplayName(station){
    if(station?.siteName)return station.siteName;
    const site=reviewedPhysicalSite(station);if(site)return site.label;
    const reviewed=station?.countryCode==='FR'&&reviewedPlaceNames.get(station.id);
    if(reviewed)return reviewed;
    const source=plainText(station?.name),rawOperator=text(station?.physicalOperator?.name),operator=plainText(rawOperator).replace(/\s*\|\s*[A-Z]{2}[*:][A-Z0-9]{3}\s*$/iu,'');
    const network=registerNetwork(source,rawOperator),shownOperator=operatorDisplayName(rawOperator);
    const name=network==null?readablePlaceName(source,rawOperator,shownOperator)||source:source;
    const parts=plainText(station?.address).replace(/_/gu,' ').split(',').map(p=>p.trim()).filter(p=>/[\p{L}\d]/u.test(p));
    const street=parts[0]||'';
    const operatorLabel=network||(technicalStationLabel(operator,{})?'':shownOperator);
    const placed=/^\d+[a-z]?$/iu.test(street)&&parts[1]?street+' '+parts[1]:street;
    const location=technicalStationLabel(placed,{})||!/\p{L}{2}/u.test(placed)?readableCase(cleanStationLabel(parts.slice(1).find(p=>!technicalStationLabel(p.replace(/^\d{4,5} /u,''),{})&&/\p{L}{3}/u.test(p))||'').replace(/^\d{4,5} /u,'')):readableCase(placed);
    const key=x=>x.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
    const same=(x,y)=>key(x)===key(y);
    // A verified FR address sometimes already carries a public place label
    // before the street and postal locality. "FECAMP" alone then adds no detail.
    const town=station?.countryCode==='FR'?parts.slice(1).map(p=>/^\d{5} (.+)$/u.exec(p)?.[1]).find(Boolean):null;
    const nameIsTown=!!town&&same(name,town);
    const nameIsTechnical=network!=null||!readablePlaceName(source,rawOperator,shownOperator)||technicalStationLabel(source,station)||technicalStationLabel(name,station)||
      !!location&&([source,name].some(x=>bareCode(x))||[source,name].some(x=>same(x,operator)||same(x,shownOperator)));
    const isRoad=p=>/^(?:\d+[a-z]? )?(?:rue|rte\.?|route|av\.?|avenue|boulevard|bd\.?|allée|chemin|impasse|quai|place|cours|passage|voie|d\d+|n\d+)(?: |$)/iu.test(p);
    const place=placeLabel(station,source,street,nameIsTechnical);
    if(place)return place;
    if(!nameIsTechnical&&!nameIsTown)return name.length<4&&location?name+' · '+location:name;
    if(town&&location&&!isRoad(location)&&isRoad(parts[1]||'')&&key(location).endsWith(' '+key(town)))return location;
    if(location&&!same(location,town||''))return operatorLabel&&!same(operatorLabel,location)?operatorLabel+' · '+location:location;
    if(!location&&name&&network==null&&!same(name,operator))return name;
    return operatorLabel||'Borne de recharge';
  }
  const V7_DC_POINTS=[[0,175],[10,175],[20,170],[30,160],[40,145],[50,125],[60,105],[70,85],[80,60],[85,42],[90,28],[95,16],[98,10],[100,6]];
  const SUBSCRIPTION_KEY='tccV9SelectedSubscriptionsV1';
  const congestionSelections=new Map(); // toggled independently per EVSE and offer
  // France prices and Electra-only discounts: https://www.go-electra.com/fr/electra-plus/
  const ELECTRA_PLUS_PLANS=[
    {id:'electra-plus-essential',label:'Electra+ Essentiel',provider:'Electra',monthlyFeeEur:1.99,discountPerKwhEur:0.10},
    {id:'electra-plus-smart',label:'Electra+ Smart',provider:'Electra',monthlyFeeEur:4.99,discountPerKwhEur:0.20}
  ];

  function selectedSubscriptions(w){
    try{const raw=JSON.parse(w.localStorage.getItem(SUBSCRIPTION_KEY)||'[]');return Array.isArray(raw)?[...new Set(raw.map(text).filter(Boolean))]:[];}catch(_){return[];}
  }
  function selectedSubscriptionsForConfig(w,cfg){
    const selected=selectedSubscriptions(w);
    return cfg?.preproductionCandidateBase?selected.filter(id=>!ELECTRA_PLUS_PLANS.some(plan=>plan.id===id)):selected;
  }
  function saveSelectedSubscriptions(w,ids){const clean=[...new Set((ids||[]).map(text).filter(Boolean))];try{w.localStorage.setItem(SUBSCRIPTION_KEY,JSON.stringify(clean));}catch(_){}return clean;}
  function subscriptionLabel(row){const provider=text(row?.provider),label=text(row?.label),id=text(row?.id);if(label&&label!==id)return label;if(provider&&provider!==id)return provider;return id;}
  function subscriptionOptionsForArea(area,countryCode,catalogue=[]){
    const options=new Map(),country=text(countryCode).toUpperCase(),reached=(area?.query?.countryCodes||[country]).map(code=>text(code).toUpperCase());
    const stations=area?.stations||[],allOperators=area?.availableOperators||[];
    const stationIds=new Set(stations.flatMap(st=>[text(st.id),...(st.aliases||[]),...(st.evses||[]).flatMap(evse=>[text(evse.id),...(evse.aliases||[]),...(evse.pdcIds||[])])]).filter(Boolean));
    const catalogueInRadius=(catalogue||[]).filter(offer=>{
      if(!stations.length&&!allOperators.length)return false;
      const scoped=[...(offer.stationIds||[]),...(offer.evseIds||[])].map(text).filter(Boolean);
      if(scoped.length)return scoped.some(id=>stationIds.has(id));
      const operators=[...(offer.operatorIds||[]),...(offer.operatorAliases||[]),...(offer.networkIds||[]),...(offer.networkAliases||[])].map(value=>text(value).toLowerCase()).filter(Boolean);
      if(operators.length)return stations.some(st=>[text(st.physicalOperator?.id),text(st.physicalOperator?.name),text(st.networkBrand)].some(value=>operators.includes(value.toLowerCase())))||allOperators.some(op=>[text(op.id),text(op.name)].some(value=>operators.includes(value.toLowerCase())));
      return offer?.metadata?.countryWideVerified===true;
    });
    const offers=[...catalogueInRadius,...(area?.subscriptionOfferPool||[]),...stations.flatMap(station=>station?.offers||[])];
    for(const offer of offers){
      const id=text(offer?.subscriptionId);if(!id)continue;
      const countries=(offer?.countries||[]).map(value=>text(value).toUpperCase());
      if(countries.length&&!countries.includes('*')&&!countries.some(code=>reached.includes(code)))continue;
      const metadata=offer?.metadata||{},label=text(metadata.subscriptionName||metadata.subscriptionLabel||offer?.subscriptionName||offer?.provider||id);
      const promotionEnd=text(offer?.monthlyFeePromotionEnd||metadata.promotionEnd),feeCurrent=!promotionEnd||promotionEnd>=new Date().toISOString().slice(0,10);
      const monthlyFeeEur=feeCurrent?num(offer?.monthlyFeeEur??metadata.monthlyFeeEur):null,annualFeeEur=num(offer?.annualFeeEur??metadata.annualFeeEur);
      if(!options.has(id))options.set(id,{id,label,provider:text(offer?.provider)||label,countries:[country],monthlyFeeEur,annualFeeEur,feeNote:feeCurrent?'':'Mensualité à vérifier après promotion',coverageNote:text(metadata.coverageNote||offer?.coverageNote),source:text(metadata.source||offer?.source),validationDate:text(metadata.validationDate||metadata.validatedAt)});
    }
    const localElectra=stations.some(st=>/electra/i.test(text(st.physicalOperator?.id)+' '+text(st.physicalOperator?.name)))||allOperators.some(op=>/electra/i.test(text(op.id)+' '+text(op.name)));
    if(!area?.preproductionCandidate&&reached.includes('FR')&&localElectra)for(const plan of ELECTRA_PLUS_PLANS){
      if(!options.has(plan.id))options.set(plan.id,{...plan,countries:['FR'],coverageNote:'Bornes Electra avec tarif direct unique vérifié · −'+plan.discountPerKwhEur.toFixed(2)+' €/kWh',source:'Electra+',validationDate:'2026-10-13'});
    }
    return [...options.values()].sort((a,b)=>subscriptionLabel(a).localeCompare(subscriptionLabel(b),'fr'));
  }
  async function loadSubscriptionCatalogue(w,cfg,fetchData=w.fetch.bind(w)){
    if(cfg.preproductionCandidateBase)return[];
    const base=String(cfg.runtimeBase||'.').replace(/\/$/,'');
    const files=['france-direct-offers.json','electra-direct-france.json'];
    const results=await Promise.all(files.map(async file=>{
      try{const response=await fetchData(`${base}/data/v9/${file}`,{cache:'no-cache'});if(!response.ok)return[];
        const payload=await response.json();return Array.isArray(payload.subscriptionOffers)?payload.subscriptionOffers:[];
      }catch(_){return[];}
    }));
    return results.flat();
  }
  function renderSubscriptionSelector(w,options,countryCode,stations=[]){
    const compare=w.document.getElementById('compare'),card=compare?.querySelector('.card');if(!card)return;
    let box=w.document.getElementById('v9SubscriptionSelector');
    if(!box){box=w.document.createElement('div');box.id='v9SubscriptionSelector';box.className='v9-search-box';const primary=card.querySelector('button.primary');if(primary)card.insertBefore(box,primary);else card.appendChild(box);}
    const selected=new Set(selectedSubscriptions(w)),rows=(options||[]).slice();
    const emspProviders=[...new Set((stations||[]).flatMap(st=>st?.offers||[])
      .filter(offer=>/^(emsp|roaming)$/i.test(text(offer?.kind))||/electra|electroverse/i.test(text(offer?.provider)))
      .map(offer=>text(offer?.provider)).filter(name=>/electra|electroverse/i.test(name)))];
    const emspMessage=emspProviders.length?' Les tarifs '+emspProviders.join(', ')+' affichés dans les résultats sont des prix eMSP, distincts d’un abonnement.':'';
    const choices=rows.map(row=>'<label style="display:flex;align-items:flex-start;gap:8px;margin:0;padding:5px 2px"><input type="checkbox" value="'+esc(row.id)+'"'+(selected.has(text(row.id))?' checked':'')+' style="width:auto;margin:2px 0 0"><span><b>'+esc(subscriptionLabel(row))+'</b>'+(row.monthlyFeeEur!=null?' · '+esc(formatCurrencyAmount(row.monthlyFeeEur,'EUR'))+'/mois':row.annualFeeEur!=null?' · '+esc(formatCurrencyAmount(row.annualFeeEur,'EUR'))+'/an':row.feeNote?' · '+esc(row.feeNote):'')+'<span class="small" style="display:block">'+esc(row.coverageNote||row.provider)+'</span>'+(row.source||row.validationDate?'<span class="small" style="display:block">'+esc([row.source,row.validationDate].filter(Boolean).join(' · '))+'</span>':'')+'</span></label>').join('');
    const active=rows.filter(row=>selected.has(text(row.id))).length,open=!!box.querySelector('.v9-subscription-list')?.open;
    box.innerHTML=(rows.length?'<details class="v9-subscription-list"'+(open?' open':'')+'><summary><b>Abonnements</b><span class="v9-summary-value">'+(active?active+' actif'+(active>1?'s':''):rows.length+' possible'+(rows.length>1?'s':'')+' ici')+'</span></summary>'+
        '<div class="small" style="margin-top:6px">Coche ceux que tu possèdes. Le tarif s’applique seulement aux bornes concernées ; les frais mensuels sont indiqués à part.</div><div id="v9SubscriptionChoices" role="group" aria-label="Abonnements recharge, sélection multiple" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:3px;max-height:320px;overflow:auto;margin-top:8px">'+choices+'</div>'+
        '<div class="row" style="margin-top:8px"><button type="button" class="secondary v9-sub-none" style="width:auto">Aucun abonnement</button></div></details>':
        '<b>Abonnements</b><div class="small" style="margin-top:4px">Aucun tarif d’abonnement vérifié pour les bornes de cette zone.'+esc(emspMessage)+'</div>');
    const selectedIds=()=>[...box.querySelectorAll('#v9SubscriptionChoices input:checked')].map(input=>text(input.value));
    box.querySelector('#v9SubscriptionChoices')?.addEventListener('change',event=>{
      const changed=event.target,plans=ELECTRA_PLUS_PLANS.map(plan=>plan.id);
      if(changed?.checked&&plans.includes(text(changed.value)))for(const input of box.querySelectorAll('#v9SubscriptionChoices input'))if(input!==changed&&plans.includes(text(input.value)))input.checked=false;
      saveSelectedSubscriptions(w,selectedIds());if(box._v9SubscriptionTimer)w.clearTimeout(box._v9SubscriptionTimer);box._v9SubscriptionTimer=w.setTimeout(()=>{box._v9SubscriptionTimer=null;w.compare();},150);
    });
    box.querySelector('.v9-sub-none')?.addEventListener('click',()=>{saveSelectedSubscriptions(w,[]);w.compare();});
  }

  const rankingWeights=()=>({price:.5,distance:.5}); // 'price' and 'distance' sort on that one value
  const DEFAULT_RANKING_MODE='costPerKm';
  function rankRows(rows,mode=DEFAULT_RANKING_MODE,limit=20){
    const rankable=x=>Number.isFinite(x.total)&&(!x.evaluation||pricedBest(x.evaluation));
    const time=x=>x.rankingChoices?.length?
      Math.min(...x.rankingChoices.map(choice=>num(choice.score?.totalTimeMinutes)??Infinity)):
      (num(x.score?.totalTimeMinutes)??Infinity);
    const cost=x=>x.rankingChoices?.length?
      Math.min(...x.rankingChoices.map(choice=>num(choice.costPerKm)??Infinity)):
      (num(x.costPerKm)??Infinity);
    const available=(rows||[]).filter(x=>rankable(x)&&Number.isFinite(x.distanceKm));
    // Same-price or unpriced co-located points must never inherit source load order.
    // Station IDs are sufficient for cached station cards; individual variants
    // also need exact EVSE/connector keys, including unpriced variants.
    const lex=(a,b)=>a<b?-1:a>b?1:0;
    const identities=x=>{
      const st=x.station||{};
      const evses=(st.evses||[]).map(e=>[text(e.id||e.evseId||e.pdcId),
        (e.connectors||[]).map(c=>text(c.id||c.connectorId)).filter(Boolean).sort()]).sort((a,b)=>lex(JSON.stringify(a),JSON.stringify(b)));
      return JSON.stringify([text(x.stationKey),text(x.evaluation?.best?.evseId||x.evseId),
        text(x.evaluation?.best?.connectorId||x.connectorId||x.powerLine?.connectorId),evses,
        text(x.powerLine?.kind),text(x.powerLine?.powerKw??x.displayPowerKw)]);
    };
    const nameTie=(a,b)=>text(a.station?.name).localeCompare(text(b.station?.name),'fr')||
      lex(text(a.station?.id||a.station?.canonicalId||a.station?.stationId),text(b.station?.id||b.station?.canonicalId||b.station?.stationId))||
      lex(text(a.station?.countryCode),text(b.station?.countryCode))||lex(identities(a),identities(b));
    const unknown=(rows||[]).filter(x=>!rankable(x)&&Number.isFinite(x.distanceKm)).sort((a,b)=>a.distanceKm-b.distanceKm||nameTie(a,b));
    if(mode==='price'){
      available.sort((a,b)=>a.total-b.total||a.distanceKm-b.distanceKm||nameTie(a,b));
      return available.concat(unknown).slice(0,limit);
    }
    if(mode==='distance'){
      // A road estimate compares with a road; a straight line does not.
      available.sort((a,b)=>Number(a.distanceEstimated===true)-Number(b.distanceEstimated===true)||a.distanceKm-b.distanceKm||a.total-b.total||nameTie(a,b));
      return available.concat(unknown).slice(0,limit);
    }
    if(mode==='totalTime'){
      available.sort((a,b)=>time(a)-time(b)||a.total-b.total||a.distanceKm-b.distanceKm||nameTie(a,b));
      return available.concat(unknown).slice(0,limit);
    }
    if(mode==='costPerKm'){
      const withCost=available.filter(x=>Number.isFinite(cost(x))),withoutCost=available.filter(x=>!Number.isFinite(cost(x)));
      withCost.sort((a,b)=>cost(a)-cost(b)||a.total-b.total||a.distanceKm-b.distanceKm||nameTie(a,b));
      withoutCost.sort((a,b)=>a.total-b.total||a.distanceKm-b.distanceKm||nameTie(a,b));
      return withCost.concat(withoutCost,unknown).slice(0,limit);
    }
    if(!available.length)return unknown.slice(0,limit);
    const costs=available.map(x=>x.total),distances=available.map(x=>x.distanceKm),minC=Math.min(...costs),maxC=Math.max(...costs),minD=Math.min(...distances),maxD=Math.max(...distances),w=rankingWeights(mode);
    for(const row of available){const cn=maxC===minC?0:(row.total-minC)/(maxC-minC),dn=maxD===minD?0:(row.distanceKm-minD)/(maxD-minD);row.shellScore=w.price*cn+w.distance*dn;}
    available.sort((a,b)=>a.shellScore-b.shellScore||a.total-b.total||a.distanceKm-b.distanceKm||nameTie(a,b));
    return available.concat(unknown).slice(0,limit);
  }
  function combineDateTime(date,time,startValue=null){
    if(!date||!time)return null;
    const midnight=text(time)==='24:00',normalized=midnight?'00:00':text(time);
    let d=new Date(date+'T'+normalized+':00');
    if(!Number.isFinite(d.getTime()))return null;
    if(midnight)d=new Date(d.getTime()+24*60*60*1000);
    if(startValue){const start=new Date(startValue);if(Number.isFinite(start.getTime())&&d<=start)d=new Date(d.getTime()+24*60*60*1000);}
    return d.toISOString();
  }
  function dcCurve(condition='normal',profile='realistic'){
    const cf=condition==='warm'?1:(condition==='cold'?.68:.86),pf=profile==='optimistic'?1.08:(profile==='conservative'?.88:1);
    return V7_DC_POINTS.map(([soc,powerKw])=>({soc,powerKw:Math.max(3,powerKw*cf*pf)}));
  }
  function readInputs(w){
    const get=id=>w.document.getElementById(id),date=get('simDate')?.value||'',time=get('simTime')?.value||'',unplug=get('simUnplugTime')?.value||'',startAt=combineDateTime(date,time),disconnectAt=unplug?combineDateTime(date,unplug,startAt):null;
    const rawRadius=text(get('simMaxDistance')?.value),radius=rawRadius===''?0:Math.max(0,num(rawRadius)||0);
    const operatorSelect=get('simOperatorFilter'),selectedOperatorIds=operatorSelect?.multiple?[...operatorSelect.selectedOptions].map(option=>text(option.value)).filter(Boolean):(text(operatorSelect?.value)?[text(operatorSelect.value)]:[]),operatorMode=operatorSelect?.dataset?.v9Mode||(selectedOperatorIds.length?'selected':'all'),operatorIds=operatorMode==='all'?[]:operatorMode==='tesla'?['tesla']:selectedOperatorIds;
    const powerSelect=get('simPowerType'),acCheckbox=get('simPowerAc'),dcCheckbox=get('simPowerDc'),connectorKinds=acCheckbox&&dcCheckbox?[...(acCheckbox.checked?['AC']:[]),...(dcCheckbox.checked?['DC']:[])]:powerSelect?.multiple?[...powerSelect.selectedOptions].map(option=>text(option.value)).filter(v=>v==='AC'||v==='DC'):(text(powerSelect?.value)&&text(powerSelect?.value)!=='all'?[text(powerSelect.value)]:[]);
    const minPowerInput=num(get('simMinPowerKw')?.value),maxPowerInput=num(get('simMaxPowerKw')?.value);
    const minPowerKw=minPowerInput!=null?Math.max(1,minPowerInput):null,maxPowerKw=maxPowerInput!=null?Math.max(1,maxPowerInput):null;
    const targetInput=get('simTarget'),targetValue=num(targetInput?.value);
    const assumedFullTarget=!!(targetInput&&text(targetInput.value)===''&&startAt&&disconnectAt);
    return{startSoc:num(get('simNow')?.value),targetSoc:assumedFullTarget?100:targetValue,assumedFullTarget,date,time,startAt,disconnectAt,hasEndTime:!!unplug,condition:get('simCondition')?.value||'normal',profile:get('simProfile')?.value||'realistic',batteryCapacityKwh:num(get('v9BatteryCapacity')?.value),consumptionKwhPer100Km:num(get('v9Consumption')?.value),vehicleMaxAcKw:num(get('v9MaxAc')?.value),vehicleMaxDcKw:num(get('v9MaxDc')?.value),operatorMode,operatorIds,connectorKinds,minPowerKw,maxPowerKw,rankingMode:get('simRanking')?.value||DEFAULT_RANKING_MODE,radiusKm:radius,originText:gpsOrigin(w,get('simOrigin')?.value)||text(get('simOrigin')?.value),originLabel:gpsOrigin(w,get('simOrigin')?.value)?text(get('simOrigin')?.value):null};
  }
  // The address shown for a GPS position is only a name: the search keeps the exact position.
  const GPS_ORIGIN_KEY='tccV9GpsOriginV1';
  function gpsOrigin(w,value){
    try{const saved=JSON.parse(w.localStorage.getItem(GPS_ORIGIN_KEY)||'null');return saved?.label&&saved.label===text(value)?text(saved.coordinates)||null:null;}catch(_){return null;}
  }
  function addressLabel(address={}){
    const country=text(address.country_code).toUpperCase(),road=text(address.road||address.pedestrian||address.footway||address.path||address.square||address.place),
      number=road?text(address.house_number):'',town=text(address.city||address.town||address.village||address.municipality||address.hamlet||address.suburb);
    if(!town)return null;
    const street=['FR','GB','MA'].includes(country)?[number,road]:[road,number];
    return[street.filter(Boolean).join(' '),[text(address.postcode),town].filter(Boolean).join(' ')].filter(Boolean).join(', ');
  }
  function reverseAddressUrl(lat,lon){return`https://nominatim.openstreetmap.org/reverse?format=jsonv2&addressdetails=1&lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`;}
  function setOrigin(w,value,coordinates){
    const input=w.document.getElementById('simOrigin');
    try{coordinates?w.localStorage.setItem(GPS_ORIGIN_KEY,JSON.stringify({label:value,coordinates})):w.localStorage.removeItem(GPS_ORIGIN_KEY);}catch(_){}
    input.value=value;input.dataset.v9Coordinates='true';
    input.dispatchEvent(new w.Event('input',{bubbles:true}));
  }
  // One postal code belongs to several countries (78210: Saint-Cyr-l'École, Varkaus in Finland, San Antonio in Texas).
  // Only the countries whose stations are read here are searched; when two of them share the code, the driver chooses.
  // ADDING A COUNTRY TO TCC: add it here too, and the shape of its postal codes in postalCode() if it is a new one
  // (tests/v9-postal-code.test.mjs fails as long as this list and scripts/covered_countries.py differ).
  const POSTAL_COUNTRIES={FR:'France',DE:'Allemagne',IT:'Italie',ES:'Espagne',CH:'Suisse',BE:'Belgique',NL:'Pays-Bas',GB:'Royaume-Uni',MA:'Maroc',LU:'Luxembourg',PT:'Portugal'};
  const postalScope=()=>{const names=Object.values(POSTAL_COUNTRIES);return names.length+' pays couverts ('+names.join(', ')+')';};
  const postalCode=value=>{const code=text(value).replace(/\s+/g,' ').toUpperCase().replace(/^L ?- ?(?=\d{4}$)/,'');
    return/^(?:\d{4,5}|\d{4}-\d{3}|\d{2} \d{3}|\d{4} ?[A-Z]{2}|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})$/.test(code)?code.replace(/^(\d{2}) (\d{3})$/,'$1$2'):null;};
  function postalPlaces(code,rows){
    const places=new Map();
    for(const row of Array.isArray(rows)?rows:[]){
      const country=text(row?.address?.country_code).toUpperCase(),lat=num(row?.lat),lon=num(row?.lon);
      if(!country||lat==null||lon==null||places.has(country))continue;
      const {city,town,village,municipality,hamlet,suburb}=row.address,label=addressLabel({postcode:code,city,town,village,municipality,hamlet,suburb})||code;
      places.set(country,{country,label:[label,text(row.address.country)].filter(Boolean).join(', '),coordinates:lat.toFixed(6)+', '+lon.toFixed(6)});
    }
    return[...places.values()].sort((a,b)=>a.label.localeCompare(b.label,'fr'));
  }
  // True when the search can go on; false when the driver has something to choose or to complete first.
  async function locatePostalCode(w,input){
    const code=input.originLabel?null:postalCode(input.originText);if(!code)return true;
    const note=w.document.getElementById('v9OriginNote'),say=message=>{if(note)note.textContent=message;};
    let places;
    try{
      const response=await w.fetch('https://nominatim.openstreetmap.org/search?format=jsonv2&addressdetails=1&limit=20&accept-language=fr&countrycodes='+Object.keys(POSTAL_COUNTRIES).join(',').toLowerCase()+'&postalcode='+encodeURIComponent(code),{headers:{Accept:'application/json'}});
      if(!response.ok)throw new Error('postal code lookup '+response.status);
      places=postalPlaces(code,await response.json());
    }catch(_){say('Le code postal n’a pas pu être recherché. Ajoute la ville, par exemple « '+code+' » suivi de son nom.');return false;}
    if(!places.length){say('Code postal '+code+' introuvable dans les '+postalScope()+'. Ajoute la ville ou le pays.');return false;}
    if(places.length===1){
      const [place]=places,[lat,lon]=place.coordinates.split(', ');
      try{w.sessionStorage.setItem(countryCacheKey({lat,lon}),place.country);}catch(_){}
      input.originText=place.coordinates;input.originLabel=place.label;say('Départ : '+place.label);return true;
    }
    say('Le code '+code+' existe dans plusieurs pays. Choisis ton départ :');
    if(!note)return false;
    const choices=w.document.createElement('span');choices.className='v9-origin-choices';
    for(const place of places){
      const button=w.document.createElement('button');button.type='button';button.className='secondary';button.textContent=place.label;
      button.addEventListener('click',()=>{
        const [lat,lon]=place.coordinates.split(', ');
        try{w.sessionStorage.setItem(countryCacheKey({lat,lon}),place.country);}catch(_){}
        setOrigin(w,place.label,place.coordinates);
        // Without local storage the shown name cannot carry the position: the position itself is kept.
        if(gpsOrigin(w,place.label)!==place.coordinates)setOrigin(w,place.coordinates,null);
        w.compare();
      });
      choices.appendChild(button);
    }
    note.appendChild(choices);note.scrollIntoView?.({block:'center'});
    return false;
  }
  function countryCacheKey(origin){return`tcc-v9-country:${Number(origin.lat).toFixed(3)},${Number(origin.lon).toFixed(3)}`;}
  function currencyForCountry(countryCode){return{CH:'CHF',GB:'GBP',MA:'MAD'}[text(countryCode).toUpperCase()]||'EUR';}
  function buildSession(input,countryCode){const bounded=(value,min,max,fallback)=>typeof value==='number'&&Number.isFinite(value)&&value>=min&&value<=max?value:fallback;return{startSoc:input.startSoc,targetSoc:input.targetSoc,startAt:input.startAt,disconnectAt:input.disconnectAt,targetCurrency:currencyForCountry(countryCode),batteryCapacityKwh:bounded(input.batteryCapacityKwh,10,250,75),consumptionKwhPer100Km:bounded(input.consumptionKwhPer100Km,5,60,15),vehicleMaxAcKw:bounded(input.vehicleMaxAcKw,1,43,11),vehicleMaxDcKw:bounded(input.vehicleMaxDcKw,1,500,250),chargeEfficiency:.92,chargeCurve:dcCurve(input.condition,input.profile)};}
  function diagnosticStore(w,event){try{const key='tccV9ProductionShellDiagnosticsV1',rows=JSON.parse(w.localStorage.getItem(key)||'[]');rows.unshift({...event,at:new Date().toISOString()});w.localStorage.setItem(key,JSON.stringify(rows.slice(0,20)));}catch(_){}}
  async function countryCodeForOrigin(w,origin){
    const cacheKey=countryCacheKey(origin);
    try{const cached=w.sessionStorage.getItem(cacheKey);if(cached)return cached;}catch(_){ }
    const url=reverseAddressUrl(origin.lat,origin.lon);
    const response=await w.fetch(url,{headers:{Accept:'application/json'}});if(!response.ok)throw new Error(`country lookup ${response.status}`);const data=await response.json();const code=text(data?.address?.country_code).toUpperCase();if(!/^[A-Z]{2}$/.test(code))throw new Error('country unavailable');
    try{w.sessionStorage.setItem(cacheKey,code);}catch(_){ }return code;
  }
  function adapters(w){return{teslaJson:w.TCCV9Adapters?.teslaJson,nationalCompact:w.TCCV9Adapters?.nationalCompact,directOffers:w.TCCV9Adapters?.directOffers,legacyDirectTariffs:w.TCCV9Adapters?.legacyDirectTariffs,legacyDirectStations:w.TCCV9Adapters?.legacyDirectStations,franceEmspCompact:w.TCCV9Adapters?.franceEmspCompact,franceCrosswalk:w.TCCV9Adapters?.franceCrosswalk,franceIrveStatus:w.TCCV9Adapters?.franceIrveStatus,moroccoPublic:w.TCCV9Adapters?.moroccoPublic,moroccoKilowattTariff:w.TCCV9Adapters?.moroccoKilowattTariff};}
  function verifiedExchangeRates(payload){
    if(!payload||text(payload.base).toUpperCase()!=='EUR'||!/^\d{4}-\d{2}-\d{2}$/.test(text(payload.date))||
       !Number.isFinite(Date.parse(payload.checkedAt))||!text(payload.source)||num(payload.rates?.EUR)!==1)return{EUR:1};
    const rates={EUR:1};
    for(const [currency,value] of Object.entries(payload.rates||{})){
      const rate=num(value);if(/^[A-Z]{3}$/.test(currency)&&rate!=null&&rate>0)rates[currency]=rate;
    }
    return rates;
  }
  function pinnedTeslaInventory(w,base,source,expectedSha){
    if(!/^[a-f0-9]{64}$/.test(String(expectedSha||''))||source?.id!=='tesla-global'||
       source.adapter!=='tesla-json'||source.path!=='data/tesla_stations.json'||
       !w.TCCV9Adapters?.teslaJson?.normalizePayload||!w.TCCV9Adapters?.teslaJson?.provedConfigurationOffers||!w.TCCV9PreparedCandidate?.sha256Hex)
      throw new Error('pinned Tesla inventory unavailable');
    let promise=null;
    return async function(){
      if(!promise)promise=w.fetch(`${base}/${source.path}`,{cache:'no-cache'}).then(async response=>{
        if(!response.ok)throw new Error(`Tesla inventory ${response.status}`);
        const bytes=new Uint8Array(await response.arrayBuffer());
        if(await w.TCCV9PreparedCandidate.sha256Hex(bytes,w.crypto)!==expectedSha)
          throw new Error('Tesla inventory SHA mismatch');
        const payload=JSON.parse(new TextDecoder().decode(bytes));
        const rawStations=Array.isArray(payload)?payload:payload?.stations||[];
        const stations=w.TCCV9Adapters.teslaJson.normalizePayload(payload);
        const rawById=new Map(rawStations.map(raw=>[String(raw.id),raw]));
        if(rawById.size!==rawStations.length)throw new Error('Tesla inventory duplicate source IDs');
        // Preserve exact source configuration scope. The common engine still rejects
        // incomplete or unsupported billed components. Tesla is never projected
        // onto a national catalogue: source configurations define its scope.
        return stations.map(station=>{
          const offers=w.TCCV9Adapters.teslaJson.provedConfigurationOffers(rawById.get(station.sourceStationId),station);
          const provedIds=new Set(offers.map(offer=>offer.id));
          return {...station,offers,
            unparsedOffers:(station.offers||[]).filter(offer=>!provedIds.has(offer.id)).map(offer=>({
              id:offer.id,channel:'Direct',scope:{evseId:offer.evseIds?.[0],connectorId:null},
              rawOffer:offer,calculationStatus:'not_evaluated'})),
            status:{state:'unknown',updatedAt:station.status?.updatedAt||null,sourceId:'tesla-global'}};
        });
      }).catch(error=>{promise=null;throw error;});
      return promise;
    };
  }
  const franceProof=(()=>{
'use strict';
// Standalone qualification helper. Bind proof to the exact data manifest before
// consuming. This module has no effect on access, calculation or source rows.
const TAG='FR|proof:';
const s=x=>String(x??'').trim();
const evse=x=>s(x).toUpperCase().replace(/[\s*\-]/gu,'');
const norm=x=>s(x).normalize('NFKC').toLowerCase().replace(/\s+/gu,' ');
const fullHash=x=>/^[a-f0-9]{64}$/u.test(s(x));
const sourceIds=new Set(['france-national','prepared:france-national','prepared:FR:irve_static','prepared:FR:irve_national']);
const byKey=o=>JSON.stringify(o);
function buildIndex(proof,scope){
  if(proof?.schemaVersion!==1||proof.kind!=='displayOnlyFranceSiteProof'||!scope||
     !fullHash(scope.staticSha256)||!fullHash(scope.platformSha256)||
     proof.evidence?.staticSha256!==scope.staticSha256||proof.evidence?.platformSha256!==scope.platformSha256||
     !Array.isArray(proof.groups)||proof.groups.length>10000)return null;
  const index=new Map(),groupIds=new Set();
  for(const g of proof.groups){
    if(!/^[a-f0-9-]{36}$/u.test(g.id||'')||groupIds.has(g.id)||
       !Array.isArray(g.site)||g.site.length!==5||![g.site[2],g.site[3]].every(Number.isFinite)||
       ![g.site[0],g.site[1],g.site[4]].every(x=>typeof x==='string'&&s(x))||
       !Array.isArray(g.hours)||!g.members||typeof g.members!=='object'||Array.isArray(g.members))return null;
    const entries=Object.entries(g.members);
    if(entries.length<2||entries.length>100)return null;
    const within=new Set();
    for(const [member,points] of entries){
      if(!s(member)||index.has(member)||!points||typeof points!=='object'||Array.isArray(points))return null;
      const expected=new Map();
      for(const [id,profiles] of Object.entries(points)){
        if(!id||id!==evse(id)||within.has(id)||!Array.isArray(profiles)||!profiles.length)return null;
        const values=new Set();
        for(const lane of profiles){
          if(!Array.isArray(lane)||lane.length!==3||!['AC','DC'].includes(lane[1])||
            !Number.isFinite(lane[2])||lane[2]<=0)return null;
          if(typeof lane[0]!=='string')return null;
          values.add(byKey([norm(lane[0]),lane[1],lane[2]]));
        }
        expected.set(id,values);within.add(id);
      }
      if(!expected.size)return null;
      index.set(member,{g,expected});
    }
    groupIds.add(g.id);
  }
  return index;
}
function accessKey(access){
  if(!access||['private','restricted','reviewed','industrial','check','closed'].includes(norm(access.siteAccess)))return null;
  return byKey([access.siteAccess||null,access.kind||null,access.parkingType||null,
    access.parkingRestrictions||null,access.days||access.hours||access.schedule||null]);
}
function keyFor(st,index){
  if(st?.countryCode!=='FR'||!st.id||!(index instanceof Map))return null;
  const authoritative=new Set((st.provenance||[]).filter(p=>sourceIds.has(p.sourceId)&&s(p.sourceStationId)).map(p=>p.sourceStationId));
  if(authoritative.size!==1)return null;
  const id=[...authoritative][0];
  const found=index.get(id);
  if(!found)return null;
  const {g,expected}=found;
  const [name,address,lat,lon,operator]=g.site;
  if(norm(st.name)!==norm(name)||norm(st.address)!==norm(address)||norm(st.physicalOperator?.name)!==norm(operator)||
     st.latitude!==lat||st.longitude!==lon)return null;
  const actual=new Map(),original=new Map();
  for(const e of (st.evses||[])){
    const points=[...new Set(e.pdcIds||[])];
    if(!points.length||!Array.isArray(e.connectors)||!e.connectors.length)return null;
    for(const raw of points){
      const p=evse(raw);
      if(!p||!expected.has(p)||(original.has(p)&&original.get(p)!==raw))return null;
      original.set(p,raw);
      if(!actual.has(p))actual.set(p,new Set());
      for(const c of e.connectors){
        const lane=byKey([norm(e.label),s(c.kind).toUpperCase(),Number(c.powerKw)]);
        if(!expected.get(p).has(lane))return null;
        actual.get(p).add(lane);
      }
    }
  }
  if(actual.size!==expected.size||[...actual].some(([p,k])=>k.size!==expected.get(p).size))return null;
  const access=accessKey(st.access);
  if(!access||!Array.isArray(st.access.raw)||byKey(st.access.raw)!==byKey(g.hours))return null;
  return TAG+g.id+'|'+access;
}
return {buildIndex,keyFor,TAG};

  })();
  function franceProofLoader(w,base,remote){
    if(!remote?.franceProofScope)return async()=>null;
    let pending;
    return ()=>pending??=(async()=>{
      try{
        const response=await remote.fetchData(base+'/data/v9/france-display-proof.json.gz');
        if(!response.ok||!w.DecompressionStream||!response.body)return null;
        const decoded=await new Response(response.body.pipeThrough(new w.DecompressionStream('gzip'))).json();
        return franceProof.buildIndex(decoded,remote.franceProofScope);
      }catch(_){return null;}
    })();
  }
  // One bad answer from the network must not remove a whole country: two more tries, then the search says what is missing.
  async function steadyFetch(w,url,{timeout=20000,signal,verify,promised=false,cache}={}){
    const begun=Date.now(),wait=[400,1500];
    for(let turn=0;;turn++){
      let failed,error;
      try{
        const response=await w.fetch(url,{signal:signal||w.AbortSignal?.timeout?.(timeout),...(turn&&!cache?{cache:'reload'}:cache?{cache}:{})});
        if(response.ok){
          const bytes=await response.arrayBuffer();
          if(!verify||await verify(bytes))return new Response(bytes);
          error=new Error('Données TCC corrompues pour '+url);
        }else failed=response;
      }catch(reason){error=reason;}
      const worthwhile=!failed||failed.status>=500||[408,425,429].includes(failed.status)||promised&&failed.status===404;
      if(turn===wait.length||!worthwhile||signal?.aborted||Date.now()-begun>=timeout){if(failed)return failed;throw error;}
      await new Promise(resolve=>setTimeout(resolve,wait[turn]));
    }
  }
  function missingSourcesText(errors,sources,countryCode){
    const failed=[...new Set((errors||[]).map(e=>e.sourceId))].map(id=>[id,sources?.get(id)]),can=(source,...names)=>names.some(n=>(source?.capabilities||[]).includes(n));
    if(!failed.length)return'';
    const named=code=>{try{return new Intl.DisplayNames(['fr'],{type:'region'}).of(code)||code;}catch(_){return code||'';}};
    const physical=(errors||[]).filter(e=>e.sourceId!=='tesla-global'&&(!sources?.get(e.sourceId)||can(sources.get(e.sourceId),'inventory','connectors')));
    const country=[...new Set((physical.length?physical:[{}]).map(e=>e.countryCode||countryCode).filter(Boolean))].map(named).join(', ');
    const says=[];
    if(failed.some(([id])=>id==='tesla-global'))says.push('les stations Tesla manquent');
    if(failed.some(([id,s])=>id!=='tesla-global'&&(!s||can(s,'inventory','connectors'))))says.push('des bornes manquent'+(country?' ('+country+')':''));
    if(failed.some(([id,s])=>s&&!can(s,'inventory','connectors')&&(s.capabilities||[]).join()!=='status'))says.push('des prix manquent');
    return says.length?'Une partie des données n’a pas pu être chargée : '+says.join(', ')+'.':'';
  }
  function renderMissingSources(w,area){
    w.document.getElementById('v9MissingSources')?.remove();
    const message=missingSourcesText(area?.failedSources,area?.sourceCatalogue,area?.query?.countryCode),results=w.document.getElementById('results');
    if(!message||!results)return;
    const box=w.document.createElement('div'),line=w.document.createElement('p'),button=w.document.createElement('button');
    box.id='v9MissingSources';box.className='warn box';box.setAttribute('role','alert');
    line.textContent=message;button.type='button';button.className='secondary';button.textContent='Réessayer';
    button.onclick=()=>{button.disabled=true;button.textContent='Nouvel essai…';w.compare();};
    box.append(line,button);results.before(box);
  }
  async function loadVerifiedPublicData(w,cfg,base){
    const hex=/^[a-f0-9]{64}$/u;
    if(cfg.preproductionCandidateBase||!hex.test(cfg.publicDataEngine||'')||!w.crypto?.subtle)return null;
    const repository='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
    const localBase=new URL(base+'/',w.document.baseURI);
    const siteRoot=new URL('../',localBase);
    const digest=async bytes=>Array.from(new Uint8Array(await w.crypto.subtle.digest('SHA-256',bytes)),
      b=>b.toString(16).padStart(2,'0')).join('');
    try{
      const pointerResult=await steadyFetch(w,repository+'v9-public-data/current.json',{cache:'no-store',timeout:4500});
      if(!pointerResult.ok)return null;
      const pointer=await pointerResult.json();
      if(pointer.schemaVersion!==1||!/^[a-f0-9]{40}$/u.test(pointer.revision)||!hex.test(pointer.manifestSha256))return null;
      const immutable=repository+pointer.revision+'/';
      const manifestResult=await steadyFetch(w,immutable+'data-manifest.json',{timeout:4500,promised:true,verify:async bytes=>await digest(bytes)===pointer.manifestSha256});
      if(!manifestResult.ok)return null;
      const encoded=await manifestResult.arrayBuffer();
      const manifest=JSON.parse(new TextDecoder().decode(encoded));
      if(manifest.schemaVersion!==1||manifest.engine!==cfg.publicDataEngine||!manifest.files)return null;
      const fetchData=async (input,opts={})=>{
        const url=new URL(input,w.document.baseURI);
        if(url.origin!==siteRoot.origin||!url.pathname.startsWith(siteRoot.pathname))return w.fetch(input,opts);
        const file=url.pathname.slice(siteRoot.pathname.length);
        const expected=Object.hasOwn(manifest.files,file)&&manifest.files[file];
        if(!hex.test(expected||''))return new Response(null,{status:404});
        return steadyFetch(w,immutable+file,{signal:opts.signal,promised:true,verify:async bytes=>await digest(bytes)===expected});
      };
      const [registry,profiles]=await Promise.all([
        fetchData(base+'/data/v9/source-registry.json'),
        fetchData(base+'/data/v9/vehicle-profiles.json')
      ]);
      if(!registry.ok||!profiles.ok)return null;
      return {fetchData,registry:await registry.json(),profiles:await profiles.json(),snapshotId:manifest.snapshotId,revision:pointer.revision,franceProofScope:{
        staticSha256:manifest.files['runtime/data/v9/france-static/all.json.gz'],
        platformSha256:manifest.files['snapshot-inputs/FR/platforms/electra/source-locations.json.gz']
      }};
    }catch(_){
      return null;
    }
  }
  async function createEngine(w,cfg,remote){
    if(!w.TCCV9RuntimeEngine||!w.TCCV9BrowserLoaders||!w.TCCV9BrowserRouting)throw new Error('V9 runtime dependency missing');
    const base=String(cfg.runtimeBase||'.').replace(/\/$/,'');
    const fetchData=remote?.fetchData||w.fetch.bind(w);
    const [historicalRegistry,vehicleProfiles]=remote?[remote.registry,remote.profiles]:await Promise.all([
      fetchData(`${base}/data/v9/source-registry.json`,{cache:'no-cache'}).then(r=>{if(!r.ok)throw new Error(`registry ${r.status}`);return r.json();}),
      fetchData(`${base}/data/v9/vehicle-profiles.json`,{cache:'no-cache'}).then(r=>{if(!r.ok)throw new Error(`vehicle profiles ${r.status}`);return r.json();})
    ]);
    const exchangeUrl=new URL('../data/exchange_rates.json',w.location.href).toString();
    const exchange=await fetchData(exchangeUrl,{cache:'no-cache'}).then(async r=>{
      if(!r.ok){if(cfg.fxArtifactSha256)throw new Error('Pinned FX unavailable');return null;}
      const bytes=new Uint8Array(await r.arrayBuffer());
      if(cfg.fxArtifactSha256&&await w.TCCV9PreparedCandidate.sha256Hex(bytes,w.crypto)!==cfg.fxArtifactSha256)throw new Error('Pinned FX SHA mismatch');
      return JSON.parse(new TextDecoder().decode(bytes));
    }).catch(error=>{if(cfg.fxArtifactSha256)throw error;return null;});
    let registry=historicalRegistry,
      loaders=cfg.preproductionCandidateBase?{}:
        w.TCCV9BrowserLoaders.createRegistryLoaders({registry,basePath:base,adapters:adapters(w),fetchImpl:fetchData}),
      preparedCandidate=null;
    if(cfg.preproductionCandidateBase){
      // NEVER blend unevaluated candidate tariffs into the historical priced catalog.
      if(cfg.mode!=='candidate'||cfg.preproductionIsolated!==true||!/^[a-f0-9]{64}$/.test(String(cfg.nationalPolicySha256||''))||!w.TCCV9PreparedCandidate?.loadPrepared||!w.TCCV9CanonicalAdapter?.toFragments)
        throw new Error('isolated preproduction candidate not configured safely');
      if(cfg.g66DescriptorSha256)cfg.g66DiagnosticTransport=await w.TCCV9G66Preview.create(w,cfg);
      const preview=await w.TCCV9PreparedCandidate.loadPrepared({
        g66Transport:cfg.g66DiagnosticTransport,
        baseUrl:cfg.preproductionCandidateBase,fetchImpl:w.fetch.bind(w),adapter:w.TCCV9CanonicalAdapter,
        cryptoImpl:w.crypto,origin:w.location.href,expectedIndexSha256:cfg.preparedIndexSha256,expectedNationalPolicySha256:cfg.nationalPolicySha256
      });
      if(preview.candidate.bundleId!==cfg.preparedBundleId)throw new Error('prepared bundle identity mismatch');
      registry=preview.registry;loaders=preview.loaders;preparedCandidate=preview.candidate;
      const tesla=historicalRegistry.sources?.find(source=>source.id==='tesla-global');
      const teslaLoader=pinnedTeslaInventory(w,base,tesla,cfg.teslaArtifactSha256);
      if(registry.sources.some(source=>source.id==='tesla-global'))throw new Error('Tesla source collision');
      registry={...registry,autonomousTesla:true,sources:[...registry.sources,tesla]};
      loaders={...loaders,'tesla-global':teslaLoader};
    }
    const routeProvider=w.TCCV9BrowserRouting.osrmProvider();
    const engine=w.TCCV9RuntimeEngine.createEngine({registry,loaders,routeProvider,vehicleProfiles});
    engine.__tccFranceProof=franceProofLoader(w,base,remote);
    engine.__tccFxRates=verifiedExchangeRates(exchange);
    engine.__tccSources=new Map((registry.sources||[]).map(source=>[source.id,source]));
    engine.__tccPreparedCandidate=preparedCandidate;
    return engine;
  }
  function straightLineDistanceKm(origin,station){
    const lat1=num(origin?.lat??origin?.latitude),lon1=num(origin?.lon??origin?.longitude),lat2=num(station?.latitude),lon2=num(station?.longitude);
    if([lat1,lon1,lat2,lon2].some(value=>value==null))return null;
    const rad=Math.PI/180,dLat=(lat2-lat1)*rad,dLon=(lon2-lon1)*rad,a=Math.sin(dLat/2)**2+Math.cos(lat1*rad)*Math.cos(lat2*rad)*Math.sin(dLon/2)**2;
    return 12742*Math.atan2(Math.sqrt(a),Math.sqrt(Math.max(0,1-a)));
  }
  function rowsFromArea(area,origin=area?.query?.origin){return(area.rankedStations||area.stations||[]).map(st=>{const evaluation=area.sessionEvaluations?.[st.id],best=pricedBest(evaluation),score=area.stationScores?.[st.id],route=area.routes?.byStationId?.[st.id],routedDistance=num(score?.distanceKm??route?.distanceKm);return{station:st,evaluation,score,route,total:num(best?.total),costPerKm:num(best?.costPerRecoveredKm),recoveredKm:num(evaluation?.recoveredKm??best?.result?.recoveredKm),distanceKm:routedDistance??straightLineDistanceKm(origin,st),distanceEstimated:routedDistance==null||route?.estimated==='straight'||(route?.estimated===true?'road':false)};});}
  function maxPower(st){let max=0;for(const evse of st?.evses||[])for(const c of evse?.connectors||[])max=Math.max(max,num(c?.powerKw)||0);return max;}
  function connectorKind(c={}){const raw=text(c.kind||c.currentType||c.powerType||c.plugName||c.plugType).toUpperCase();if(raw.includes('DC')||raw.includes('CCS')||raw.includes('CHADEMO'))return'DC';if(raw.includes('AC')||raw.includes('TYPE2')||raw.includes('TYPE 2'))return'AC';const power=num(c.powerKw);return power!=null&&power>22?'DC':'AC';}
  // The French register gives one power for a point with two plugs. A point that also has a direct current plug keeps that plug only.
  function realEvses(station){
    const all=station?.evses||[],power=(evse,c)=>c.powerKw??c.power??evse.powerKw,wrong=(evse,c)=>unverifiedAcPower(connectorKind(c),power(evse,c));
    if(!all.some(evse=>(evse.connectors||[]).some(c=>wrong(evse,c))))return all;
    const direct=evse=>(evse.connectors||[]).some(c=>connectorKind(c)==='DC'),dc=new Set(all.filter(direct).flatMap(evse=>evse.pdcIds||[]).map(text));
    return all.flatMap(evse=>{
      const right=(evse.connectors||[]).filter(c=>!wrong(evse,c));
      if(right.length===(evse.connectors||[]).length)return[evse];
      if(direct(evse))return[{...evse,connectors:right}];
      const ids=evse.pdcIds||[],gone=new Set(ids.map(text).filter(id=>dc.has(id)));
      if(right.length||!gone.size)return[evse];
      if(gone.size===ids.length)return[];
      const kept=ids.filter(id=>!gone.has(text(id)));
      return[{...evse,pdcIds:kept,stalls:kept.length,aliases:(evse.aliases||[]).filter(alias=>!gone.has(text(alias).replace(/^irve-pdc:/u,'')))}];
    });
  }
  // Belib' sells its rapid points at one price whatever the plug; its list only names the plug of the old register.
  const everyPlugOffer=offer=>offer?.metadata?.network==='Belib'&&offer.metadata.chargerClass==='boostPlus'?{...offer,connectorKinds:[]}:offer;
  function powerLines(row){
    if(row?.powerLine)return[row.powerLine];
    const map=new Map(),station=row?.station||{};
    for(const [evseIndex,evse] of realEvses(station).entries())for(const connector of evse.connectors||[]){
      const power=floorPower(connector.powerKw??connector.power??evse.powerKw);if(power==null||power<=0)continue;
      const kind=connectorKind(connector),key=kind+':'+power,current=map.get(key)||{kind,powerKw:power,evseIds:new Set()};
      current.evseIds.add(text(evse.id||evse.evseId||evse.idTag)||'evse-'+evseIndex);map.set(key,current);
    }
    return [...map.values()].map(line=>({kind:line.kind,powerKw:line.powerKw,count:line.evseIds.size})).sort((a,b)=>a.kind.localeCompare(b.kind)||b.powerKw-a.powerKw);
  }
  function formatMinutes(value){const n=num(value);if(n==null)return'—';const total=Math.max(0,Math.round(n)),h=Math.floor(total/60),m=total%60;return h?h+' h '+String(m).padStart(2,'0')+' min':m+' min';}
  function formatRate(value,currency,unit){const n=num(value);if(n==null)return null;return Number(n).toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:3})+' '+text(currency||'EUR').toUpperCase()+'/'+unit;}
  function tariffRateLabels(offer){
    const pricing=offer?.pricing||{},rules=[...(Array.isArray(pricing.rules)?pricing.rules:[]),...(pricing.componentGroups||[]).flatMap(group=>group.rules||[])],labels=[],seen=new Set();
    if(pricing.verifiedTimeBands){
      const [price,bands,flat,cap]=pricing.verifiedTimeBands;
      const clock=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
      labels.push(formatRate(price,offer.currency,'kWh'));
      if(flat>0)labels.push(formatCurrencyAmount(flat,offer.currency)+' à la connexion');
      for(const [a,b,seconds,rate,limit] of bands){
        labels.push(formatRate(rate,offer.currency,'h')+' de connexion ('+clock(a)+'–'+clock(b)+
          ', après '+seconds/60+' min'+(limit!=null?', jusqu’à '+limit/60+' min':'')+(cap>0?', au plus '+formatCurrencyAmount(cap,offer.currency):'')+')');
      }
      return labels;
    }
    if(pricing.type==='stay_schedule'){
      const currency=offer?.currency,money=value=>formatCurrencyAmount(value,currency),long=n=>n%60?n+' min':n/60+' h';
      for(const period of pricing.periods||[]){
        const hours=pricing.periods.length>1?' ('+text(period.start)+'–'+text(period.end)+')':'';
        (period.tiers||[]).forEach(([from,price,block],index,all)=>{
          const until=all[index+1]?.[0],once=until!=null&&until-from===block;
          if(price>0)labels.push(money(price)+(once?(from?' de '+long(from)+' à '+long(until)+' de connexion':' les '+long(until).replace(/^1 h$/,'60 min')+' premières de connexion'):' par '+long(block)+' de connexion entamée'+(from?' après '+long(from):''))+hours);
        });
        if(num(period.flatEur)>0)labels.push(money(period.flatEur)+' de forfait'+hours);
        if(period.extraKwh)labels.push(formatRate(period.extraKwh.eurPerKwh,currency,'kWh')+' au-delà de '+period.extraKwh.over+' kWh'+hours);
        if(num(period.capEur)>0)labels.push('Plafond '+money(period.capEur)+hours);
      }
      return labels;
    }
    if(pricing.type==='electroverse_restrictions'){
      const rates=pricing.fallbackRates||{},currency=pricing.currency||offer?.currency||'EUR';
      const add=(value,unit)=>{const label=formatRate(value,currency,unit);if(label&&!labels.includes(label))labels.push(label);};
      add(rates.energy,'kWh');add(rates.chargingMinute,'min de charge');add(rates.parkingMinute,'min de stationnement');
      if(num(rates.flat)>0)labels.push(formatCurrencyAmount(rates.flat,currency)+' frais fixes');
      for(const rule of rules){const r=rule?.rates||{};add(r.energy,'kWh');add(r.chargingMinute,'min de charge');add(r.parkingMinute,'min de stationnement');}
      return labels;
    }
    const fields=['pricePerKwh','pricePerMinute','chargePerMinute','chargingTimePerMinuteEur','connectedTimePerMinuteEur','idlePerMinute','connectionFee','sessionFeeEur','connectedTimeComponentEur','connectedTimeBlockEur'];
    const positive=rule=>fields.some(key=>(num(rule?.[key])??0)>0)||(Array.isArray(rule?.ocpiDurationBands)&&rule.ocpiDurationBands.some(b=>(num(b?.[3])??0)>0));
    const zeroPlaceholder=rule=>{
      const values=fields.map(key=>num(rule?.[key])).filter(value=>value!=null);
      return values.length>0&&values.every(value=>value===0)&&!positive(rule)&&
        !(Array.isArray(rule?.ocpiDurationBands)&&rule.ocpiDurationBands.some(b=>(num(b?.[3])??0)>0));
    };
    const hasPricedWindow=rules.some(rule=>rule?.scope!=='allDay'&&positive(rule));
    const add=(value,unit,currency,qualifier='')=>{
      if((num(value)??0)<=0)return;
      const label=formatRate(value,currency,unit);if(!label)return;
      const full=label+qualifier;if(!seen.has(full)){seen.add(full);labels.push(full);}
    };
    // One energy price at every hour: said once, without its hours.
    const oneEnergyPrice=new Set(rules.map(rule=>num(rule?.pricePerKwh)).filter(value=>value>0)).size===1&&
      rules.some(rule=>rule?.scope==='allDay'&&num(rule.pricePerKwh)>0&&!(rule.daysOfWeek??rule.days)?.length);
    for(const rule of rules){
      if(hasPricedWindow&&rule?.scope==='allDay'&&zeroPlaceholder(rule))continue;
      const currency=rule?.currency||pricing.currency||offer?.currency;
      if(Array.isArray(rule?.powerBands)&&rule.powerBands.length){
        for(const band of rule.powerBands){
          const lower=num(band?.minKw),upper=num(band?.maxKw),rate=formatRate(band?.ratePerMinute,currency,'min');
          if(!rate)continue;
          const range=lower==null?'':upper==null||upper>=1000?' (≥ '+lower+' kW délivrés)':' ('+lower+'–'+upper+' kW délivrés)';
          const label=rate+range;if(!seen.has(label)){seen.add(label);labels.push(label);}
        }
        const fee=num(rule.connectionFee);
        if(fee>0){const label=formatCurrencyAmount(fee,currency)+' frais de connexion';if(!seen.has(label)){seen.add(label);labels.push(label);}}
        continue;
      }
      const week=rule?.daysOfWeek??rule?.days;const days=(Array.isArray(week)?week:[]).map(d=>['dim.','lun.','mar.','mer.','jeu.','ven.','sam.'][d]).filter(Boolean);
      const window=(days.length?' '+days.join(', '):'')+(rule?.scope==='allDay'?'':' ('+text(rule?.start||'')+'–'+text(rule?.end||'')+')');
      const energyStep=num(rule?.energyStepWh);
      add(rule?.pricePerKwh,'kWh',currency,(rule?.energyRounding==='started_kwh'||energyStep===1000?' entamé':energyStep>1000?' par tranche de '+String(energyStep/1000).replace('.',',')+' kWh entamée':'')+(oneEnergyPrice?'':window));
      if(num(rule?.connectedTimeFreeMinutes)!=null){
        const hourly=rule.connectedTimeAfterFreeStepSeconds===3600;
        add(hourly?rule.connectedTimePerMinuteAfterFreeEur*60:rule.connectedTimePerMinuteAfterFreeEur,hourly?'h entamée':'min',currency,
          (rule.connectedTimeAfterFreeStepSeconds===60?' entamée':'')+' après '+rule.connectedTimeFreeMinutes+' min de connexion');
      }
      add(rule?.pricePerMinute,'min',currency,' connecté'+window);
      add(rule?.chargePerMinute??rule?.chargingTimePerMinuteEur,'min',currency,' charge'+window);
      add(rule?.connectedTimePerMinuteEur,'min',currency,' connecté'+window);
      add(rule?.idlePerMinute,'min',currency,' après charge'+window);
      add(rule?.congestionTimePerMinute,'min congestion',currency,' dès '+(num(rule?.congestionStartSoc)??80)+' %'+window);
      const afterPhase={CONNECTED_TIME:'connexion',TIME:'charge',PARKING_TIME:'stationnement'}[rule?.afterMinutesComponent];
      if((num(rule?.afterMinutesRate)??0)>0&&afterPhase&&num(rule?.afterMinutesThreshold)!=null){
        add(rule.afterMinutesRate,'min',currency,' de '+afterPhase+(num(rule.afterMinutesThreshold)>0?' après '+rule.afterMinutesThreshold+' min de session':'')+window);
        if((num(rule.afterMinutesCap)??0)>0&&['whole_session','night_window_local_per_night'].includes(rule.afterMinutesCapMode)){
          const label='Plafond des frais '+(num(rule.afterMinutesThreshold)>0?'après seuil ':'de '+afterPhase+' ')+formatCurrencyAmount(rule.afterMinutesCap,currency)+(rule.afterMinutesCapMode==='whole_session'?' par session':' par nuit ('+text(rule.afterMinutesCapStart)+'–'+text(rule.afterMinutesCapEnd)+')');
          if(!seen.has(label)){seen.add(label);labels.push(label);}
        }
      }
      for(const [field,description] of [['connectionFee','frais de connexion'],['sessionFeeEur','frais de session'],['connectedTimeComponentEur','temps connecté']]){
        const value=num(rule?.[field]);if(value==null||value===0)continue;
        const label=formatCurrencyAmount(value,currency)+' '+description+window;
        if(!seen.has(label)){seen.add(label);labels.push(label);}
      }
      if(num(rule?.connectedTimeBlockMinutes)>0&&num(rule?.connectedTimeBlockEur)!=null){
        const label=formatCurrencyAmount(rule.connectedTimeBlockEur,currency)+' / '+rule.connectedTimeBlockMinutes+' min connectées'+window;
        if(!seen.has(label)){seen.add(label);labels.push(label);}
      }
      if(num(rule?.minimumSessionEur)>0){const label='Minimum '+formatCurrencyAmount(rule.minimumSessionEur,currency)+window;if(!seen.has(label)){seen.add(label);labels.push(label);}}
      if(Array.isArray(rule?.ocpiDurationBands))for(const band of rule.ocpiDurationBands){
        // [kind, from, until, price], in seconds since plug-in.
        const kind={ENERGY:['kWh','',rule?.pricePerKwh],TIME:['min',' de charge',rule?.chargePerMinute??rule?.chargingTimePerMinuteEur],PARKING_TIME:['min',' de stationnement',rule?.idlePerMinute],FLAT:['','',rule?.connectionFee]}[text(band?.[0]).toUpperCase()];
        if(kind){
          const price=num(band?.[3]),from=(num(band?.[1])??0)/60,until=num(band?.[2]);
          if(!(price>0)||price===num(kind[2]))continue;
          // The same price while charging and while parked: one price for the whole connection.
          const twin=other=>rule.ocpiDurationBands.some(b=>text(b?.[0]).toUpperCase()===other&&num(b?.[1])===num(band[1])&&num(b?.[2])===until&&num(b?.[3])===price);
          const whole=kind[1]===' de charge'&&twin('PARKING_TIME');
          if(kind[1]===' de stationnement'&&twin('TIME'))continue;
          const minutes=n=>String(Math.round(n*10)/10).replace('.',',');
          const label=(kind[0]?formatRate(price,currency,kind[0]):formatCurrencyAmount(price,currency)+' de frais fixes')+(whole?' de connexion':kind[1])+(from>0?' après '+minutes(from)+' min de session':'')+(until!=null?" jusqu’à "+minutes(until/60)+' min':'')+window;
          if(!seen.has(label)){seen.add(label);labels.push(label);}
          continue;
        }
        const rate=formatRate(band?.[3],currency,'min');if(!rate)continue;
        const label=rate+' ('+text(band?.[0])+'–'+text(band?.[1])+' min)';if(!seen.has(label)){seen.add(label);labels.push(label);}
      }
    }
    add(pricing.pricePerKwh,'kWh',pricing.currency||offer?.currency);
    add(pricing.pricePerMinute,'min',pricing.currency||offer?.currency,' connecté');
    add(pricing.chargePerMinute??pricing.chargingTimePerMinuteEur,'min',pricing.currency||offer?.currency,' charge');
    const longFee=pricing.longConnectionFee;
    if(num(longFee?.eurPerHourAfterThreshold)>0){
      const label=formatRate(longFee.eurPerHourAfterThreshold,pricing.currency||offer?.currency,'h')+' après '+longFee.thresholdMinutes+' min';
      if(!seen.has(label)){seen.add(label);labels.push(label);}
    }
    const parked=pricing.postChargeFee,minuteFee=pricing.minuteFeeUnknown;
    if(labels.length&&parked){
      const price=num(parked.blockEur)>0&&num(parked.blockMinutes)>0?formatCurrencyAmount(parked.blockEur,offer?.currency)+' par '+parked.blockMinutes+' min '+(parked.rounding==='started_block'?'entamées ':''):num(parked.eurPerMinute)>0?formatRate(parked.eurPerMinute,offer?.currency,'min')+' ':null;
      if(price)labels.push(price+'après la charge'+(num(parked.connectedMinutes)>0?', dès '+parked.connectedMinutes+' min de connexion':'')+(num(parked.graceMinutes)>0?', '+parked.graceMinutes+' min offertes':'')+
        (parked.exemptLocalWindows||[]).map(span=>', gratuit '+text(span.start)+'–'+text(span.end)).join('')+(num(parked.maximumEur)>0?', '+formatCurrencyAmount(parked.maximumEur,offer?.currency)+' au plus':'')+
        (parked.nightCap?', '+formatCurrencyAmount(parked.nightCap.eur,offer?.currency)+' au plus entre '+text(parked.nightCap.start)+' et '+text(parked.nightCap.end):''));
    }
    if(labels.length&&minuteFee)labels.push(formatRate(minuteFee.eurPerMinute,offer?.currency,'min')+(minuteFee.fromMinute>0?' après '+minuteFee.fromMinute+' min':'')+', portée non précisée');
    if(labels.length&&num(pricing.maximumTotalEur)>0)labels.push('Plafond '+formatCurrencyAmount(pricing.maximumTotalEur,pricing.currency||offer?.currency)+' par session');
    if(!labels.length&&rules.some(rule=>num(rule?.pricePerKwh)===0))labels.push(formatRate(0,pricing.currency||offer?.currency,'kWh'));
    return labels;
  }
  function appliedTariffRateLabels(item,offer){
    const result=item?.result||{},components=result.components||{};
    if(components.powerMinute||offer?.pricing?.type==='stay_schedule')return tariffRateLabels(offer);
    const charged=(value,key)=>{
      if(!value||typeof value!=='object')return false;
      if((num(value[key])??num(value[key]?.totalEur)??0)>0)return true;
      return Object.values(value).some(child=>Array.isArray(child)?child.some(part=>charged(part,key)):charged(child,key));
    };
    const groups=(components.componentGroups||[]).filter(group=>group?.matched);
    const segments=[
      ...(components.segmentedPricing?.segments||[]),
      ...(components.energyTimeline?.segments||[]),
      ...groups.flatMap(group=>group?.components?.segmentedPricing?.segments||[])
    ];
    const entries=segments.filter(segment=>segment?.rule).map(segment=>({rule:segment.rule,components:segment.components||{}}));
    if(!entries.length)entries.push(...groups.filter(group=>group?.rule).map(group=>({rule:group.rule,components:group.components||{}})));
    if(!entries.length&&result.matchedRule)entries.push({rule:result.matchedRule,components});
    if(!entries.length)return[];
    const used=entries.map(({rule,components:part})=>({
      ...rule,
      idlePerMinute:charged(part,'parkingTime')?rule.idlePerMinute:null,
      congestionTimePerMinute:charged(part,'congestionTime')?rule.congestionTimePerMinute:null
    }));
    const labels=tariffRateLabels({currency:item?.currency||offer?.currency,pricing:{rules:used}});
    for(const window of components.postCharge?.appliedRateWindows||[]){
      if((num(window?.billedMinutes)??0)<=0||(num(window?.costEur)??0)<=0)continue;
      const rate=formatRate(window.eurPerMinute,item?.currency||offer?.currency,'min après charge');
      if(rate)labels.push(rate+' ('+text(window.start)+'–'+text(window.end)+')');
    }
    return[...new Set(labels)];
  }
  function baseTariffsForPower(row,line){
    const station=row?.station||{},out=[],seen=new Set(),connectors=[];
    for(const evse of station.evses||[])for(const connector of evse.connectors||[]){
      const power=num(connector.powerKw??connector.power??evse.powerKw);
      if(power!=null&&floorPower(power)===line.powerKw&&connectorKind(connector)===line.kind)connectors.push(connector);
    }
    const connectorIds=new Set(connectors.map(c=>text(c.id||c.connectorId)).filter(Boolean));
    const plugNames=new Set(connectors.map(c=>text(c.plugName||c.type).toUpperCase()).filter(Boolean));
    for(const offer of station.offers||[]){
      const kinds=Array.isArray(offer?.connectorKinds)?offer.connectorKinds.map(v=>text(v).toUpperCase()).filter(Boolean):[];
      if(kinds.length&&!kinds.includes(text(line.kind).toUpperCase()))continue;
      const min=num(offer?.minPowerKw),max=num(offer?.maxPowerKw);
      if(min!=null&&line.powerKw<floorPower(min))continue;
      if(max!=null&&line.powerKw>floorPower(max))continue;
      const ids=(offer?.connectorIds||[]).map(text).filter(Boolean);
      if(ids.length&&![...connectorIds].some(id=>ids.includes(id)))continue;
      const plugs=(offer?.plugNames||[]).map(v=>text(v).toUpperCase()).filter(Boolean);
      if(plugs.length&&![...plugNames].some(name=>plugs.includes(name)))continue;
      const provider=text(offer?.provider||offer?.network||offer?.operator||'tarif');
      for(const rate of tariffRateLabels(offer)){
        const label=rate+' · '+provider;
        if(!seen.has(label)){seen.add(label);out.push(label);}
      }
    }
    return out;
  }
  function evaluatedBaseTariffs(row){
    const station=row?.station||{},item=row?.evaluation?.best,labels=[];
    if(!item||!['cpo_direct','direct','subscription'].includes(text(item.kind).toLowerCase()))return labels;
    const offer=(station.offers||[]).find(candidate=>text(candidate?.id||candidate?.offerId)===text(item.offerId));
    const result=item.result||{},segments=[
      ...(result?.components?.segmentedPricing?.segments||[]),
      ...(result?.components?.energyTimeline?.segments||[])
    ];
    const rules=segments.map(segment=>segment?.rule).filter(Boolean);
    if(!rules.length&&result.matchedRule)rules.push(result.matchedRule);
    const effectiveOffer=offer||{currency:item.currency,pricing:{rules}};
    const rates=rules.length?tariffRateLabels({currency:item.currency||effectiveOffer.currency,pricing:{rules}}):tariffRateLabels(effectiveOffer);
    for(const rate of rates){const label=rate+' · '+text(item.provider||'tarif');if(!labels.includes(label))labels.push(label);}
    return labels;
  }
  function renderPowerLines(row){
    const lines=powerLines(row);if(!lines.length)return'<div class="small">Puissance non renseignée</div>';
    const applied=row?.evaluation?.best||null;
    const appliedRules=[];
    const matched=applied?.result?.matchedRule;
    if(matched)appliedRules.push(matched);
    for(const segment of [
      ...(applied?.result?.components?.segmentedPricing?.segments||[]),
      ...(applied?.result?.components?.energyTimeline?.segments||[]),
      ...(applied?.result?.components?.compactMinute?.segments||[])
    ]){if(segment?.rule)appliedRules.push(segment.rule);}
    const appliedLabels=appliedRules.length?tariffRateLabels({currency:applied.currency||'EUR',pricing:{rules:appliedRules}}):[];
    const appliedOffer=(row?.station?.offers||[]).find(offer=>text(offer?.id||offer?.offerId)===text(applied?.offerId));
    const hasTimeWindows=(appliedOffer?.pricing?.rules||[]).some(rule=>rule?.scope!=='allDay');
    const electroversePricing=appliedOffer?.pricing?.type==='electroverse_restrictions'?appliedOffer.pricing:null;
    const electroverseLabels=[];
    if(electroversePricing){
      const components=['energy','chargingMinute','parkingMinute','flat'];
      const used=applied?.result?.components?.segments||[];
      for(const segment of used){
        let indices;try{indices=JSON.parse(segment.ruleSignature);}catch(_){continue;}
        for(const component of components){
          const index=indices?.[component],rule=index==null?null:electroversePricing.rules?.[index],value=num(rule?.rates?.[component]??electroversePricing.fallbackRates?.[component]);
          if(value==null||value===0)continue;
          const label=component==='flat'?formatCurrencyAmount(value,appliedOffer.currency||'EUR')+' frais fixes':formatRate(value,appliedOffer.currency||'EUR',{energy:'kWh',chargingMinute:'min de charge',parkingMinute:'min de stationnement'}[component]);
          if(label&&!electroverseLabels.includes(label))electroverseLabels.push(label);
        }
      }
    }
    return'<div class="v9-power-lines" style="margin-top:8px">'+lines.map(line=>{
      const fallback=applied&&!hasTimeWindows&&appliedOffer?tariffRateLabels(appliedOffer):[];
      const longFee=appliedOffer?.pricing?.longConnectionFee;
      const longFeeLabels=longFee?tariffRateLabels({currency:appliedOffer.currency,pricing:{longConnectionFee:longFee}}):[];
      const tariffs=[...new Set([...(electroverseLabels.length?electroverseLabels:appliedLabels.length?appliedLabels:fallback),...longFeeLabels])];
      const provider=text(applied?.provider||'');
      const baseLine=tariffs.length
        ?'<div class="small" style="color:#c7d0d9">Base utilisée: '+tariffs.map(esc).join(' · ')+(provider?' · '+esc(provider):'')+(hasTimeWindows&&appliedOffer?.pricing?.timeZone==='UTC'?' · horaires UTC':'')+'</div>'
        :row?.evaluation?.best
          ?'<div class="small" style="color:#c7d0d9">Tarif unitaire appliqué non détaillé · prix final ci-dessous</div>'
          :'<div class="small" style="color:#c7d0d9">Tarif de base non disponible</div>';
      return '<div class="small" style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start"><span>'+esc(line.kind)+' · <b>'+(unverifiedFranceDcPower(row?.station,line.kind,line.powerKw)||unverifiedAcPower(line.kind,line.powerKw)?'Puissance à vérifier':line.powerKw+' kW')+'</b>'+baseLine+'</span><span>'+line.count+' PDC</span></div>';
    }).join('')+'</div>';
  }
  const MAP_CSS=`
    #v9MapSummary{margin:10px 0;background:#11151a;border:1px solid #28323d;color-scheme:dark}
    #v9MapSummary .v9-map-head{display:flex;align-items:center;justify-content:space-between;gap:10px}
    #v9MapSummary .v9-map-head button{width:auto;min-height:42px;margin:0;padding:6px 16px;font-family:inherit;font-size:15px;font-weight:600;line-height:1.2}
    .v9-map-modes{display:inline-flex;border:1px solid #333c46;border-radius:12px;overflow:hidden}
    #v9MapSummary .v9-map-modes button{border:0;border-radius:0;background:#0d0f13;color:#d7dde4}
    #v9MapSummary .v9-map-modes button.primary{background:#f4a64a;color:#17110a}
    #v9MapSummary .v9-map-filters{border:0;background:none;color:#8fc7ff;padding:6px 4px}
    .v9-map-note{margin-top:8px}
    .v9-map-touch-help{display:none;margin-top:8px}
    @media(pointer:coarse){.v9-map-touch-help{display:block}}
    .v9-map-frame{position:relative;height:560px;height:clamp(380px,calc(100vh - 150px - var(--v9-top,0px)),760px);height:clamp(380px,calc(100dvh - 150px - var(--v9-top,0px)),760px);margin:10px 0 0;overflow:hidden;border-radius:14px;background:#e5e3df;isolation:isolate}
    @media(max-width:700px){.v9-map-frame{margin-left:-6px;margin-right:-6px}}
    .v9-map-frame.v9-map-full{position:fixed;inset:0;z-index:2147483000;height:auto;margin:0;border-radius:0}
    .v9-map-open #v9FloatingNavigation{display:none}
    .v9-map-locked{overflow:hidden!important}
    .v9-real-map{position:absolute;inset:0;overflow:hidden;touch-action:none;cursor:grab;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;-webkit-tap-highlight-color:transparent;outline-offset:-3px}
    .v9-real-map.v9-map-dragging{cursor:grabbing}
    .v9-map-tiles,.v9-map-markers,.v9-map-layer{position:absolute;left:0;top:0;width:0;height:0}
    .v9-map-tiles{z-index:0;isolation:isolate}
    .v9-map-layer{transform-origin:0 0;will-change:transform}
    .v9-map-layer img{position:absolute;width:256px;height:256px;max-width:none;opacity:0;transition:opacity .15s;pointer-events:none}
    .v9-map-layer img.v9-loaded{opacity:1}
    .v9-map-ring{position:absolute;box-sizing:border-box;border:2px solid #1b6fd088;border-radius:50%;background:#1b6fd00d;pointer-events:none}
    .v9-map-origin{position:absolute;left:0;top:0;width:18px;height:18px;margin:-9px 0 0 -9px;box-sizing:border-box;border:3px solid #fff;border-radius:50%;background:#1b6fd0;box-shadow:0 0 0 1px #0004,0 1px 5px #0007;pointer-events:none}
    #v9MapSummary .v9-map-marker{position:absolute;left:0;top:0;width:auto;height:32px;min-height:0;margin:0;padding:0 10px;border:2px solid #fff;border-radius:16px;background:#1d2732;color:#fff;box-shadow:0 1px 5px #0007;font-family:inherit;font-size:14px;font-weight:700;line-height:1;white-space:nowrap;cursor:pointer;touch-action:none}
    #v9MapSummary .v9-map-marker::before{content:"";position:absolute;inset:-7px}
    #v9MapSummary .v9-map-marker small{margin:0 -5px 0 6px;padding:2px 6px;border-radius:9px;background:#ffffff2e;font-size:12px;font-weight:700}
    #v9MapSummary .v9-map-marker.v9-map-best small{background:#17110a26}
    #v9MapSummary .v9-map-marker.v9-map-unpriced{height:24px;min-width:24px;padding:0 6px;background:#6b747d;font-size:12px}
    #v9MapSummary .v9-map-marker.v9-map-best{z-index:2;background:#f4a64a;color:#17110a}
    #v9MapSummary .v9-map-marker.v9-map-selected{z-index:3;border-color:#1b6fd0;box-shadow:0 0 0 3px #1b6fd0,0 2px 8px #0008}
    .v9-map-tools{position:absolute;right:10px;top:10px;z-index:4;display:grid;gap:8px}
    .v9-map-full .v9-map-tools{top:calc(10px + env(safe-area-inset-top))}
    .v9-map-tools>div{display:grid;border-radius:12px;overflow:hidden;box-shadow:0 1px 5px #0006}
    #v9MapSummary .v9-map-tools button{display:grid;place-items:center;width:44px;height:44px;min-height:0;margin:0;padding:0;border:0;border-radius:0;background:#fff;color:#17202a;font-family:inherit;font-size:24px;font-weight:400;line-height:1}
    #v9MapSummary .v9-map-tools button+button{border-top:1px solid #d5dadf}
    .v9-map-tools svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
    .v9-map-credit{position:absolute;left:0;bottom:0;z-index:1;padding:2px 6px;background:#ffffffd9;color:#222!important;font-size:11px}
    .v9-map-tile-warning{display:none;position:absolute;left:10px;top:10px;z-index:1;max-width:60%;padding:6px 9px;border-radius:8px;background:#fff;color:#222;font-size:13px}
    #v9MapSelected{display:none;position:absolute;z-index:5;left:0;right:0;bottom:0;box-sizing:border-box;max-height:56%;margin:0;padding:14px 14px calc(14px + env(safe-area-inset-bottom));overflow:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;border:0;border-top:1px solid #333c46;border-radius:16px 16px 0 0;background:#151a20;color:#eef1f5;box-shadow:0 -4px 18px #0007}
    @media(min-width:800px){#v9MapSelected{right:auto;top:0;width:360px;max-height:none;border:0;border-right:1px solid #333c46;border-radius:0}}
    .v9-map-sheet-head{display:flex;align-items:flex-start;gap:10px;margin-bottom:4px}
    .v9-map-sheet-head b{flex:1;min-width:0;overflow-wrap:anywhere;font-size:17px;line-height:1.3}
    .v9-map-sheet-head strong{white-space:nowrap;font-size:20px;line-height:1.1;color:#f4a64a}
    #v9MapSelected .v9-map-close{flex:none;width:44px;height:44px;min-height:0;margin:-10px -10px -10px 0;padding:0;border:0;background:none;color:#cdd5dd;font-size:26px;line-height:1}
    .v9-map-actions{display:flex;gap:8px;margin:12px 0}
    #v9MapSelected .v9-map-actions>*{flex:1;display:grid;place-items:center;box-sizing:border-box;min-height:44px;margin:0;padding:6px 10px;border:1px solid #333c46;border-radius:12px;background:#0d0f13;color:#eef1f5;font-family:inherit;font-size:15px;font-weight:600;line-height:1.2;text-align:center;text-decoration:none}
    #v9MapSelected .v9-map-actions>.v9-map-open-row{border-color:#f4a64a;background:#f4a64a;color:#17110a}
    .v9-map-choices{margin-top:6px}
    #v9MapSelected .v9-map-choice{display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;min-height:48px;margin:0;padding:8px 0;border:0;border-top:1px solid #29313a;border-radius:0;background:none;color:#eef1f5;font-family:inherit;font-size:15px;font-weight:500;line-height:1.3;text-align:left}
    .v9-map-choice span{min-width:0;overflow-wrap:anywhere}
    .v9-map-choice strong{white-space:nowrap;color:#f4a64a}
    .v9-map-choice em{font-style:normal;white-space:nowrap;color:#a3acb6}
  `;
  // World coordinates run from 0 to 1 on both axes (Web Mercator), whatever the zoom.
  const mapWorld=(lat,lon)=>{const rad=Math.max(-85.0511,Math.min(85.0511,Number(lat)))*Math.PI/180;return{x:(Number(lon)+180)/360,y:(1-Math.log(Math.tan(rad)+1/Math.cos(rad))/Math.PI)/2};};
  const mapLatLon=(x,y)=>({lat:180/Math.PI*Math.atan(Math.sinh(Math.PI-2*Math.PI*y)),lon:x*360-180});
  // Nearby points under one label. The cheapest carries it, so a price always sits on its own station,
  // and moving the map never reshuffles the groups.
  function mapGroups(points,zoom){
    const size=256*2**zoom,wide=98,high=38,cells=new Map(),groups=[];
    const order=points.map((point,index)=>index).sort((a,b)=>(points[a].value??Infinity)-(points[b].value??Infinity)||a-b);
    for(const index of order){
      const x=points[index].x*size,y=points[index].y*size,cx=Math.floor(x/wide),cy=Math.floor(y/high);let near=null,gap=Infinity;
      for(let i=cx-1;i<=cx+1;i++)for(let j=cy-1;j<=cy+1;j++)for(const group of cells.get(i+','+j)||[]){
        const dx=Math.abs(group.px-x),dy=Math.abs(group.py-y);if(dx<wide&&dy<high&&dx+dy<gap){gap=dx+dy;near=group;}
      }
      if(near){near.indices.push(index);continue;}
      const group={lead:index,x:points[index].x,y:points[index].y,px:x,py:y,indices:[index]},key=cx+','+cy;
      groups.push(group);if(cells.has(key))cells.get(key).push(group);else cells.set(key,[group]);
    }
    return groups;
  }
  // The moving map: fingers, mouse, wheel and keyboard change the view, `paint` follows every frame, `settle` once it rests.
  function createMapView(w,canvas,{view,paint,settle,tap}){
    const MIN=2,MAX=19,still=()=>w.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true,now=()=>w.performance.now();
    const clamp=(value,low,high)=>Math.max(low,Math.min(high,value)),size=()=>256*2**view.z;
    const tiles=canvas.querySelector('.v9-map-tiles'),layers=new Map();
    let frame=0,motion=0,width=0,height=0;
    const measure=()=>{width=canvas.clientWidth;height=canvas.clientHeight;return width>0&&height>0;};
    const local=event=>{const rect=canvas.getBoundingClientRect();return{x:event.clientX-rect.left,y:event.clientY-rect.top};};
    const toWorld=point=>({x:view.x+(point.x-width/2)/size(),y:view.y+(point.y-height/2)/size()});
    const toScreen=point=>({x:(point.x-view.x)*size()+width/2,y:(point.y-view.y)*size()+height/2});
    // Keeps the place `world` under the finger at `point` while the zoom changes.
    const hold=(world,point,z)=>{view.z=clamp(z,MIN,MAX);view.x=clamp(world.x-(point.x-width/2)/size(),0,1);view.y=clamp(world.y-(point.y-height/2)/size(),0,1);draw();};
    const drawTiles=()=>{
      const level=clamp(Math.round(view.z),MIN,MAX),count=2**level,scale=2**(view.z-level)*256;
      const left=view.x*size()-width/2,top=view.y*size()-height/2;
      let layer=layers.get(level);
      // Tiles are placed from a nearby corner: far from it, coordinates get too large to stay sharp.
      if(layer&&(Math.abs(left/scale-layer.x)>300||Math.abs(top/scale-layer.y)>300)){layer.node.remove();layers.delete(level);layer=null;}
      if(!layer){const node=w.document.createElement('div');node.className='v9-map-layer';tiles.appendChild(node);layer={node,x:Math.floor(left/scale),y:Math.floor(top/scale),images:new Map()};layers.set(level,layer);}
      const wanted=new Set();
      for(let tx=Math.floor(left/scale);tx<=Math.floor((left+width)/scale);tx++)for(let ty=Math.floor(top/scale);ty<=Math.floor((top+height)/scale);ty++){
        if(ty<0||ty>=count)continue;const key=tx+'/'+ty;wanted.add(key);if(layer.images.has(key))continue;
        const image=w.document.createElement('img');image.alt='';image.draggable=false;image.decoding='async';
        image.style.left=(tx-layer.x)*256+'px';image.style.top=(ty-layer.y)*256+'px';
        image.addEventListener('load',()=>{image.classList.add('v9-loaded');image._v9Done=true;canvas.dispatchEvent(new w.CustomEvent('v9tile',{detail:true}));tidy();});
        image.addEventListener('error',()=>{image._v9Done=true;canvas.dispatchEvent(new w.CustomEvent('v9tile',{detail:false}));tidy();});
        image.src='https://tile.openstreetmap.org/'+level+'/'+((tx%count)+count)%count+'/'+ty+'.png';
        layer.images.set(key,image);layer.node.appendChild(image);
      }
      for(const [key,image] of layer.images)if(!wanted.has(key)){image.remove();layer.images.delete(key);}
      for(const [step,item] of layers){const by=2**(view.z-step);item.node.style.zIndex=step===level?1:0;item.node.style.transform='translate3d('+(item.x*256*by-left).toFixed(2)+'px,'+(item.y*256*by-top).toFixed(2)+'px,0) scale('+by+')';}
      layer.wanted=wanted.size;tidy();
    };
    // The previous zoom level stays underneath until the new one is loaded: never a blank map.
    const tidy=()=>{
      const level=clamp(Math.round(view.z),MIN,MAX),layer=layers.get(level);
      if(!layer||[...layer.images.values()].some(image=>!image._v9Done))return;
      for(const [step,item] of layers)if(step!==level){item.node.remove();layers.delete(step);}
    };
    const render=()=>{frame=0;if(!measure())return;drawTiles();paint();};
    const draw=()=>{if(!frame)frame=w.requestAnimationFrame(render);};
    const stop=()=>{w.cancelAnimationFrame(motion);motion=0;};
    const rest=()=>{stop();if(frame){w.cancelAnimationFrame(frame);}render();if(width)settle();};
    const glide=(step,time)=>{
      stop();if(still()||!measure()){step(1);rest();return;}
      const from=now(),next=()=>{const part=Math.min(1,(now()-from)/time);step(1-(1-part)**3);if(part<1)motion=w.requestAnimationFrame(next);else rest();};
      motion=w.requestAnimationFrame(next);
    };
    const zoomTo=(z,point={x:width/2,y:height/2})=>{measure();const world=toWorld(point),from=view.z,to=clamp(z,MIN,MAX);glide(part=>hold(world,point,from+(to-from)*part),240);};
    const go=target=>{const from={...view};glide(part=>{view.x=from.x+(target.x-from.x)*part;view.y=from.y+(target.y-from.y)*part;view.z=from.z+(target.z-from.z)*part;draw();},320);};
    // The view showing every point inside the part of the map left free by `pad`.
    const frameOf=(list,pad={},max=16)=>{
      measure();const box={left:46,right:62,top:46,bottom:46,...pad},xs=list.map(p=>p.x),ys=list.map(p=>p.y);
      const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
      const free={w:Math.max(80,width-box.left-box.right),h:Math.max(80,height-box.top-box.bottom)};
      const z=clamp(Math.min(max,Math.log2(free.w/256/Math.max(x1-x0,1e-9)),Math.log2(free.h/256/Math.max(y1-y0,1e-9))),MIN,MAX),scale=256*2**z;
      return{z,x:(x0+x1)/2-(box.left-box.right)/2/scale,y:(y0+y1)/2-(box.top-box.bottom)/2/scale};
    };
    // ---- Gestures ----
    const fingers=new Map();let grip=null,moved=false,trail=[],lastTap=null,pinchStart=0,pinched=false,ignoreClick=0,halted=false;
    const middle=()=>{const [a,b]=[...fingers.values()];return b?{x:(a.x+b.x)/2,y:(a.y+b.y)/2,span:Math.max(12,Math.hypot(b.x-a.x,b.y-a.y))}:a;};
    const seize=()=>{const point=middle();grip=point?{point:{...point},world:toWorld(point),z:view.z}:null;trail=[];};
    const beginMove=()=>{moved=true;seize();canvas.classList.add('v9-map-dragging');for(const id of fingers.keys())try{canvas.setPointerCapture(id);}catch{/* finger already lifted */}};
    canvas.addEventListener('pointerdown',event=>{
      if(event.pointerType==='mouse'&&event.button!==0||fingers.size>=2||!measure())return;
      const gliding=!!motion;stop();
      const point=local(event);
      if(!fingers.size){halted=gliding;moved=gliding;pinched=false;ignoreClick=0;}
      fingers.set(event.pointerId,point);
      const onMarker=!!event.target.closest?.('.v9-map-marker');
      if(fingers.size===2){pinched=true;pinchStart=moved&&!gliding?-Infinity:now();lastTap=null;}
      seize();
      grip.again=fingers.size===1&&!onMarker&&!!lastTap&&now()-lastTap.time<320&&Math.hypot(point.x-lastTap.x,point.y-lastTap.y)<36;
      grip.touch=event.pointerType!=='mouse';
      if(gliding)moved=false;
    });
    canvas.addEventListener('pointermove',event=>{
      if(!fingers.has(event.pointerId)||!grip)return;
      fingers.set(event.pointerId,local(event));
      const point=middle();
      if(grip.again&&grip.touch&&fingers.size===1){ // second tap held: slide up or down to zoom with one finger
        const slide=point.y-grip.point.y;if(!grip.sliding&&Math.abs(slide)<8)return;
        if(!grip.sliding){grip.sliding=true;moved=true;try{canvas.setPointerCapture(event.pointerId);}catch{/* finger already lifted */}}
        hold(grip.world,grip.point,grip.z+slide/110);return;
      }
      const away=Math.hypot(point.x-grip.point.x,point.y-grip.point.y),spread=point.span&&grip.point.span?Math.abs(point.span-grip.point.span):0;
      if(!moved){if(away<7&&spread<9)return;beginMove();return;}
      hold(grip.world,point,point.span&&grip.point.span?grip.z+Math.log2(point.span/grip.point.span):grip.z);
      if(fingers.size===1){trail.push({...point,time:now()});if(trail.length>12)trail.shift();}
    });
    const lift=event=>{
      if(!fingers.has(event.pointerId))return;
      const cancelled=event.type==='pointercancel',point=middle(),onMarker=!!event.target.closest?.('.v9-map-marker'),again=grip?.again,sliding=grip?.sliding;
      fingers.delete(event.pointerId);
      if(moved||pinched)ignoreClick=now();
      if(fingers.size){
        if(moved)seize();
        else if(!cancelled&&now()-pinchStart<400){pinchStart=-Infinity;const out={x:point.x,y:point.y};moved=true;fingers.clear();grip=null;zoomTo(Math.round(view.z)-1,out);}
        return;
      }
      canvas.classList.remove('v9-map-dragging');grip=null;
      if(cancelled||sliding){lastTap=null;rest();return;}
      if(moved){
        const end=now(),recent=trail.filter(item=>end-item.time<90),first=recent[0],last=recent.at(-1);
        const time=first?last.time-first.time:0,speed=time>8?{x:(last.x-first.x)/time,y:(last.y-first.y)/time}:{x:0,y:0};
        if(!pinched&&Math.hypot(speed.x,speed.y)>.25){const from={x:view.x,y:view.y},scale=size();glide(part=>{view.x=clamp(from.x-speed.x*220*part/scale,0,1);view.y=clamp(from.y-speed.y*220*part/scale,0,1);draw();},650);}
        else rest();
        lastTap=null;return;
      }
      if(halted)rest();
      if(pinched||onMarker){lastTap=null;return;}
      ignoreClick=now(); // browsers may still send this tap's click to a price close by
      if(again){lastTap=null;zoomTo(Math.round(view.z)+1,point);return;}
      lastTap={x:point.x,y:point.y,time:now()};tap();
    };
    for(const type of ['pointerup','pointercancel'])canvas.addEventListener(type,lift);
    // A drag or a pinch started on a price must not open it.
    canvas.addEventListener('click',event=>{if(ignoreClick&&now()-ignoreClick<500){event.stopPropagation();event.preventDefault();}},true);
    // Safari would otherwise zoom the whole page.
    for(const type of ['gesturestart','gesturechange','dblclick','contextmenu'])canvas.addEventListener(type,event=>event.preventDefault());
    canvas.addEventListener('touchmove',event=>event.preventDefault(),{passive:false});
    let wheelRest=0;
    canvas.addEventListener('wheel',event=>{
      event.preventDefault();stop();if(!measure())return;
      const point=local(event),step=event.deltaY*(event.deltaMode===1?18:1);
      hold(toWorld(point),point,view.z-clamp(step*(event.ctrlKey?.012:.004),-.8,.8));
      w.clearTimeout(wheelRest);wheelRest=w.setTimeout(rest,160);
    },{passive:false});
    canvas.addEventListener('keydown',event=>{
      if(event.target!==canvas)return;
      const slide={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
      if(slide)go({x:clamp(view.x+slide[0]*110/size(),0,1),y:clamp(view.y+slide[1]*110/size(),0,1),z:view.z});
      else if(event.key==='+'||event.key==='=')zoomTo(Math.round(view.z)+1);
      else if(event.key==='-')zoomTo(Math.round(view.z)-1);
      else return;
      event.preventDefault();
    });
    return{draw,rest,stop,zoomTo,go,frameOf,toScreen,size,box:()=>{measure();return{width,height};}};
  }
  // Whatever stays stuck at the top of the page must not cover what we scroll to.
  function clearStickyTop(w){
    const d=w.document,root=d.documentElement;if(!root?.style||!d.querySelectorAll)return 0;
    const top=Math.max(0,...[...d.querySelectorAll('header,#v9VersionBanner')].map(node=>/sticky|fixed/.test(w.getComputedStyle?.(node)?.position)?node.offsetHeight||0:0));
    root.style.setProperty('--v9-top',top+'px');root.style.scrollPaddingTop=top?top+8+'px':'';
    return top;
  }
  function renderMapSummary(w,area,rows){
    const engine=w.TCCV9MapPriceEngine,d=w.document;if(!engine)return;
    if(!d.getElementById('v9MapStyle')){const style=d.createElement('style');style.id='v9MapStyle';style.textContent=MAP_CSS;d.head.appendChild(style);}
    const host=d.getElementById('v9MapSummary')||d.createElement('section');host.id='v9MapSummary';host.className='box';host._v9MapStop?.();
    const bestByStation=new Map();for(const row of [...(area?.mapRankingRows||[]),...(rows||[])]){const id=text(row?.station?.id||row?.station?.canonicalId||row?.station?.stationId);if(!id)continue;const current=bestByStation.get(id),cost=num(pricedBest(row?.evaluation)?.total),previous=num(pricedBest(current?.evaluation)?.total);if(!current||current.summaryOnly&&!row.summaryOnly||(cost!=null&&(previous==null||cost<previous)))bestByStation.set(id,row);}
    const currentPoints=[...bestByStation.values()],points=(area?.mapStations?.length?area.mapStations.map(st=>{const row=bestByStation.get(text(st.id));return row?{...row,mapPage:st.page}:{station:st,mapPage:st.page};}):currentPoints).filter(row=>Number.isFinite(Number(row?.station?.latitude))&&Number.isFinite(Number(row?.station?.longitude)));
    // Prices in several currencies are compared in euros, and shown in their own.
    const inEuro=item=>{const total=num(item?.total);if(total==null)return null;const code=text(item.targetCurrency||'EUR').toUpperCase(),rate=num(area?.displayFxRates?.[code]);return code!=='EUR'&&rate>0?total/rate:total;};
    const places=points.map(row=>{const best=pricedBest(row.evaluation);return{...mapWorld(row.station.latitude,row.station.longitude),best,value:inEuro(best),
      raw:row.station?.hasRawOffer===true||(row.station?.unparsedOffers||[]).some(offer=>offer.calculationStatus==='not_evaluated')};});
    const bestShown=index=>inStationCurrency(places[index].best,points[index].station,area?.displayFxRates);
    const amountOf=index=>places[index].best?formatCurrencyAmount(bestShown(index).total,bestShown(index).targetCurrency):null;
    const lat=num(area?.query?.origin?.lat??area?.query?.origin?.latitude),lon=num(area?.query?.origin?.lon??area?.query?.origin?.lng??area?.query?.origin?.longitude);
    const origin=lat!=null&&lon!=null?mapWorld(lat,lon):null,radiusKm=num(area?.query?.radiusKm);
    // Every total of one search shares one currency; the zones are shown in euros.
    const zoneRate=num(area?.displayFxRates?.[text(places.find(place=>place.best)?.best.targetCurrency).toUpperCase()])||1;
    const zones=engine.summarizeZones(currentPoints,{precision:1}).filter(zone=>num(zone.bestPricePerKm)!=null).slice(0,12);
    const icon=path=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+path+'"/></svg>',grow='M8 3H3v5M16 3h5v5M8 21H3v-5M16 21h5v-5',shrink='M3 8h5V3M21 8h-5V3M3 16h5v5M21 16h-5v5';
    host.innerHTML='<div class="v9-map-head"><div class="v9-map-modes" role="group" aria-label="Mode d’affichage"><button type="button" class="v9-view-list">Liste</button><button type="button" class="v9-view-map">Carte</button></div><button type="button" class="v9-map-filters" hidden>Modifier la recherche</button></div>'+
      '<div id="v9MapZones" style="display:none"><div class="v9-map-frame"><div class="v9-real-map" role="region" tabindex="0" aria-label="Carte interactive des stations V9 sur fond OpenStreetMap"><div class="v9-map-tiles"></div>'+(origin?'<div class="v9-map-ring"></div><div class="v9-map-origin" role="img" aria-label="Départ"></div>':'')+'<div class="v9-map-markers"></div></div>'+
      '<div class="v9-map-tile-warning" role="status">Fond de carte indisponible. Les prix restent utilisables.</div>'+
      '<div class="v9-map-tools"><div><button type="button" class="v9-map-expand" aria-label="Plein écran">'+icon(grow)+'</button></div><div><button type="button" class="v9-map-zoom-in" aria-label="Zoomer">+</button><button type="button" class="v9-map-zoom-out" aria-label="Dézoomer">−</button></div><div>'+(origin?'<button type="button" class="v9-map-home" aria-label="Revenir au départ">'+icon('M12 2v4M12 18v4M2 12h4M18 12h4M12 6a6 6 0 1 0 0 12a6 6 0 1 0 0-12')+'</button>':'')+'<button type="button" class="v9-map-all" aria-label="Voir toutes les stations">'+icon('M4 7l5-3l6 3l5-3v13l-5 3l-6-3l-5 3zM9 4v13M15 7v13')+'</button></div></div>'+
      '<a class="v9-map-credit" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a><div id="v9MapSelected" role="dialog" aria-label="Station sélectionnée"></div></div>'+
      '<div class="small v9-map-touch-help">Pince pour zoomer. Un appui à deux doigts dézoome, deux appuis rapides zooment.</div></div>'+
      '<div id="v9MapZoneSummary" style="display:none"><div class="small v9-map-note">Prix total de la session au meilleur tarif disponible'+(area?.preproductionCandidate?' ; en gris, sans prix simulé':'')+'. Le moins cher à l’écran est en orange.</div>'+
      (zones.length?'<details class="v9-map-note"><summary>Meilleur prix au km par zone</summary><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin-top:8px">'+zones.map(z=>'<div style="padding:8px;border-radius:8px;background:#1a222b"><b>'+engine.formatPricePerKm(z.bestPricePerKm/zoneRate)+'</b><div class="small">'+esc(z.bestStation?stationDisplayName(z.bestStation):'Zone')+' · '+z.pricedStationCount+'/'+z.stationCount+' tarifée(s)</div></div>').join('')+'</div></details>':'')+'</div>';
    const results=d.getElementById('results');if(results&&host.parentNode!==results.parentNode)results.parentNode.insertBefore(host,results);
    const find=selector=>host.querySelector(selector),frame=find('.v9-map-frame'),canvas=find('.v9-real-map'),markers=find('.v9-map-markers'),sheet=find('#v9MapSelected'),ring=find('.v9-map-ring'),home=find('.v9-map-origin'),warning=find('.v9-map-tile-warning'),expand=find('.v9-map-expand');
    const viewKey=JSON.stringify({origin:area?.query?.origin,radiusKm:area?.query?.radiusKm,filters:area?.query?.filters}),saved=host._v9MapView?.key===viewKey?host._v9MapView:null;
    const start=saved?mapWorld(saved.center.lat,saved.center.lon):origin||mapWorld(46.6,2.2),view={x:start.x,y:start.y,z:saved?.zoom??12};
    let placed=!!saved,groups=[],groupZoom=null,selected=null;const shown=new Map();
    const choose=()=>{const seen=[...shown.values()];for(const item of seen)item.node.classList.toggle('v9-map-selected',selected!=null&&item.group.indices.includes(selected));};
    const paint=()=>{
      const box=map.box();
      if(groupZoom==null||Math.abs(view.z-groupZoom)>=.5){groups=mapGroups(places,view.z);groupZoom=view.z;}
      const live=new Set();
      for(const group of groups){
        const at=map.toScreen(group);if(at.x< -80||at.y< -50||at.x>box.width+80||at.y>box.height+50)continue;
        live.add(group.lead);let item=shown.get(group.lead);
        if(!item){const node=d.createElement('button');node.type='button';markers.appendChild(node);item={node};shown.set(group.lead,item);}
        if(item.group!==group){
          item.group=group;const count=group.indices.length,amount=amountOf(group.lead),raw=!amount&&group.indices.some(index=>places[index].raw);
          const label=count===1?stationDisplayName(points[group.lead].station):count+' stations proches';
          item.node.className='v9-map-marker'+(amount?'':' v9-map-unpriced');item.node.title=label;
          item.node.setAttribute('aria-label','Sélectionner '+label+' · '+(amount?'session dès '+amount:raw?'tarif incalculable':'prix non disponible'));
          item.node.innerHTML=amount?esc(amount)+(count>1?'<small>'+count+'</small>':''):count>1?String(count):'–';
        }
        item.at=at;item.node.style.transform='translate('+at.x.toFixed(1)+'px,'+at.y.toFixed(1)+'px) translate(-50%,-50%)';
      }
      for(const [lead,item] of shown)if(!live.has(lead)){item.node.remove();shown.delete(lead);}
      if(origin){const at=map.toScreen(origin),wide=radiusKm>0?radiusKm/(40075.017*Math.cos(lat*Math.PI/180))*map.size()*2:0;
        home.style.transform='translate('+at.x.toFixed(1)+'px,'+at.y.toFixed(1)+'px)';
        ring.style.display=wide>0&&wide<6000?'':'none';if(wide>0&&wide<6000){ring.style.width=ring.style.height=wide.toFixed(1)+'px';ring.style.left=(at.x-wide/2).toFixed(1)+'px';ring.style.top=(at.y-wide/2).toFixed(1)+'px';}}
    };
    const settle=()=>{
      if(groupZoom!==view.z){groupZoom=null;paint();}
      host._v9MapView={key:viewKey,center:mapLatLon(view.x,view.y),zoom:view.z};
      const box=map.box();let best=null;
      for(const item of shown.values()){const value=places[item.group.lead].value;item.node.classList.remove('v9-map-best');if(value!=null&&item.at.x>0&&item.at.y>0&&item.at.x<box.width&&item.at.y<box.height&&(!best||value<places[best.group.lead].value))best=item;}
      best?.node.classList.add('v9-map-best');choose();
    };
    const closeSheet=()=>{selected=null;sheet.style.display='none';choose();};
    const map=createMapView(w,canvas,{view,paint,settle,tap:closeSheet});
    canvas.addEventListener('v9tile',event=>{warning.style.display=event.detail?'none':'block';});
    const beside=()=>{const box=map.box(),wide=sheet.offsetWidth<box.width*.9;return sheet.style.display==='none'?{}:wide?{left:sheet.offsetWidth+46}:{bottom:sheet.offsetHeight+34};};
    const showSheet=html=>{sheet.innerHTML=html;sheet.style.display='block';sheet.scrollTop=0;sheet.querySelector('.v9-map-close')?.addEventListener('click',closeSheet);};
    const sheetHead=(title,amount)=>'<div class="v9-map-sheet-head"><b>'+esc(title)+'</b>'+(amount?'<strong>'+esc(amount)+'</strong>':'')+'<button type="button" class="v9-map-close" aria-label="Fermer">×</button></div>';
    // Brings the chosen station back into the part of the map the sheet leaves free.
    const reveal=index=>{const box=map.box(),pad={left:50,right:70,top:40,bottom:40,...beside()},at=map.toScreen(places[index]);
      const dx=at.x<pad.left?at.x-pad.left:at.x>box.width-pad.right?at.x-box.width+pad.right:0,dy=at.y<pad.top?at.y-pad.top:at.y>box.height-pad.bottom?at.y-box.height+pad.bottom:0;
      if(dx||dy)map.go({x:view.x+dx/map.size(),y:view.y+dy/map.size(),z:view.z});};
    const currentPage=()=>(Number(area?.query?.stationOffset)||0)/(Number(area?.query?.stationLimit)||160);
    const selectPoint=index=>{
      const row=points[index];if(!row)return;selected=index;
      const st=row.station,name=stationDisplayName(st),route='<a href="https://maps.google.com/maps?daddr='+encodeURIComponent(st.latitude+','+st.longitude)+'" target="_blank" rel="noopener noreferrer">Itinéraire</a>';
      if((row.summaryOnly||!row.evaluation)&&Number.isInteger(row.mapPage)){
        if(row.mapPage!==currentPage()&&area.navigateToPage){
          // Its prices are on another page of results: load it, then reopen the same station.
          host._v9MapPending=text(st.id);showSheet(sheetHead(name,amountOf(index))+'<div class="small" role="status">Chargement des tarifs…</div>');choose();reveal(index);
          Promise.resolve().then(()=>area.navigateToPage(row.mapPage)).catch(()=>{host._v9MapPending=null;if(selected===index)showSheet(sheetHead(name,amountOf(index))+'<div class="small">Les tarifs n’ont pas pu être chargés. Réessaie dans un instant.</div><div class="v9-map-actions">'+route+'</div>');});
          return;
        }
        showSheet(sheetHead(name)+'<div class="small">'+(st.hasRawOffer?'Tarif incalculable':'Prix non disponible')+' pour cette station.</div><div class="v9-map-actions">'+route+'</div>');choose();reveal(index);return;
      }
      const price=num(row.costPerKm)==null?null:num(inStationCurrency({...places[index].best,costPerRecoveredKm:num(row.costPerKm)},st,area?.displayFxRates).costPerRecoveredKm),power=row.bestChoice?.row?.powerLine||row.powerLine;
      showSheet(sheetHead(name,amountOf(index))+'<div class="small">'+[operatorDisplayName(st.physicalOperator?.name)||'Opérateur inconnu',power?[power.kind,power.powerKw,'kW'].filter(Boolean).join(' '):'',price==null?'':price.toLocaleString('fr-FR',{minimumFractionDigits:3,maximumFractionDigits:3})+' '+text(bestShown(index).targetCurrency||'EUR').replace('EUR','€')+'/km'].filter(Boolean).map(esc).join(' · ')+'</div><div class="small">'+esc(accessNotes[st.siteAccessMixed?'mixed':siteAccess(st)])+'</div>'+openingHtml({station:st,bestChoice:row.bestChoice},area?.arrival)+
        '<div class="v9-map-actions"><button type="button" class="v9-map-open-row">Voir la fiche</button>'+route+'</div>'+renderTariffs(row.evaluation,row.bestChoice?.station||st,area?.displayFxRates,area?.selectedSubscriptions||[],area?.hasEndTime,area?.includeCongestionFees,afterCharge(row.bestChoice?.row?.plan||row.plan,area?.arrival)));
      sheet.querySelector('.v9-map-open-row')?.addEventListener('click',()=>{setMode('list');const card=[...(results?.querySelectorAll('.v9-result-card')||[])].find(item=>(text(item.dataset.v9StationId)===text(st.id)||text(item.dataset.v9ZoneIds).split(' ').includes(text(st.id))));const site=card?.closest('.v9-reviewed-site');if(site)site.open=true;card?.scrollIntoView?.({behavior:'smooth',block:'center'});});
      choose();reveal(index);
    };
    const openGroup=group=>{
      const {indices}=group;if(indices.length===1){selectPoint(indices[0]);return;}
      const list=indices.map(index=>places[index]),apart=map.frameOf(list,{},18).z>view.z+.4;selected=null;
      if(indices.length>8&&apart){closeSheet();map.go(map.frameOf(list,{},18));return;}
      showSheet(sheetHead(indices.length+' stations ici')+'<div class="v9-map-choices">'+indices.slice(0,40).map(index=>{const amount=amountOf(index);return'<button type="button" class="v9-map-choice" data-index="'+index+'"><span>'+esc(stationDisplayName(points[index].station))+'</span>'+(amount?'<strong>'+esc(amount)+'</strong>':'<em>'+(places[index].raw?'Incalculable':'Sans prix')+'</em>')+'</button>';}).join('')+'</div>'+(indices.length>40?'<div class="small">Les 40 moins chères sont affichées.</div>':''));
      sheet.querySelectorAll('.v9-map-choice').forEach(button=>button.addEventListener('click',()=>selectPoint(Number(button.dataset.index))));
      choose();if(apart)map.go(map.frameOf(list,beside(),18));else reveal(group.lead);
    };
    markers.addEventListener('click',event=>{const node=event.target.closest('.v9-map-marker'),item=node&&[...shown.values()].find(entry=>entry.node===node);if(item)openGroup(item.group);});
    const everything=()=>map.frameOf([...places,...(origin?[origin]:[])],{},15);
    const setFull=full=>{host._v9MapFull=full;frame.classList.toggle('v9-map-full',full);for(const node of [d.documentElement,d.body])node.classList.toggle('v9-map-locked',full);
      expand.innerHTML=icon(full?shrink:grow);expand.setAttribute('aria-label',full?'Quitter le plein écran':'Plein écran');if(host.dataset.v9View==='map')map.rest();};
    const setMode=mode=>{
      const shownMap=mode==='map';if(shownMap)clearStickyTop(w);find('#v9MapZones').style.display=find('#v9MapZoneSummary').style.display=shownMap?'block':'none';if(results)results.style.display=shownMap?'none':'';
      for(const [button,on] of [[find('.v9-view-list'),!shownMap],[find('.v9-view-map'),shownMap]]){button.classList.toggle('primary',on);button.setAttribute('aria-pressed',String(on));}
      find('.v9-map-filters').hidden=!shownMap||!d.getElementById('v9JumpFilters');d.body.classList.toggle('v9-map-open',shownMap);host.dataset.v9View=mode;
      if(!shownMap){map.stop();setFull(false);return;}
      if(!placed&&places.length)Object.assign(view,everything());placed=true;map.rest();
      const pending=host._v9MapPending;host._v9MapPending=null;
      if(pending){const index=points.findIndex(row=>text(row.station.id)===pending);if(index>=0)selectPoint(index);}
    };
    const on=(selector,action)=>find(selector)?.addEventListener('click',action);
    on('.v9-view-list',()=>setMode('list'));
    on('.v9-view-map',()=>{setMode('map');host.scrollIntoView?.({behavior:'smooth',block:'start'});});
    on('.v9-map-filters',()=>d.getElementById('v9JumpFilters')?.click());
    on('.v9-map-zoom-in',()=>map.zoomTo(Math.floor(view.z+.01)+1));on('.v9-map-zoom-out',()=>map.zoomTo(Math.ceil(view.z-.01)-1));
    on('.v9-map-home',()=>map.go({...origin,z:Math.max(view.z,14)}));on('.v9-map-all',()=>{closeSheet();if(places.length)map.go(everything());});
    on('.v9-map-expand',()=>setFull(!host._v9MapFull));
    const escape=event=>{if(event.key!=='Escape'||host.dataset.v9View!=='map')return;if(sheet.style.display==='block')closeSheet();else if(host._v9MapFull)setFull(false);};
    d.addEventListener('keydown',escape);
    const resize=w.ResizeObserver?new w.ResizeObserver(()=>{if(host.dataset.v9View==='map')map.rest();}):null;resize?.observe(canvas);
    host._v9MapStop=()=>{map.stop();resize?.disconnect();d.removeEventListener('keydown',escape);};
    // A new sort or another page of results leaves the map open where it was.
    const reopen=host.dataset.v9View==='map';if(reopen&&host._v9MapFull)setFull(true);
    setMode(reopen?'map':'list');
  }
  function formatCurrencyAmount(value,currency){
    const amount=num(value);if(amount==null)return null;
    const code=text(currency||'EUR').toUpperCase();
    const formatted=amount.toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:2});
    return code==='EUR'?formatted+' €':formatted+' '+code;
  }
  function offerPriceCategory(item){
    const provider=text(item?.provider).toLowerCase(),offerId=text(item?.offerId).toLowerCase(),kind=text(item?.kind).toLowerCase();
    if(text(item?.subscriptionId))return'subscription:'+text(item.subscriptionId);
    // Direct CPO tariffs stay in the Direct lane even when the operator name is Electra.
    if(kind!=='emsp'&&kind!=='roaming')return'direct';
    if(provider.includes('electroverse')||offerId.includes('electroverse'))return'electroverse';
    if(provider.includes('electra')||offerId.includes('electra'))return'electra';
    return null;
  }

  // Totals are compared in the currency of the place searched, and shown in the currency of the charger's own country:
  // a French charger found from Geneva is paid in euros, a Swiss one found from Annemasse in francs.
  function inStationCurrency(item,station,fxRates={}){
    if(!item||!text(station?.countryCode))return item;
    const from=text(item.targetCurrency||'EUR').toUpperCase(),to=currencyForCountry(station.countryCode);
    const worth=code=>code==='EUR'?1:num(fxRates?.[code]);
    const rate=worth(to)/worth(from);
    if(from===to||!(rate>0)||!Number.isFinite(rate))return item;
    const convert=value=>num(value)==null?value:Math.round(Number(value)*rate*1e6)/1e6;
    return{...item,targetCurrency:to,total:convert(item.total),costPerRecoveredKm:convert(item.costPerRecoveredKm),
      congestion:item.congestion?{...item.congestion,feeAmount:convert(item.congestion.feeAmount),totalWithoutCongestion:convert(item.congestion.totalWithoutCongestion)}:item.congestion};
  }
  function displayAmount(source,fxRates={},station=null){
    const item=inStationCurrency(source,station,fxRates);
    const local=text(item?.targetCurrency||'EUR').toUpperCase(),amount=num(item?.total);
    if(amount==null)return'Prix non disponible';
    const primary=formatCurrencyAmount(amount,local);
    if(local==='EUR')return primary;
    const rate=num(fxRates?.[local]),sourceCurrency=text(item?.currency).toUpperCase();
    const euro=rate>0?amount/rate:sourceCurrency==='EUR'?num(item?.result?.totalEur):null;
    return primary+(euro==null?' (conversion en € non disponible)':' (≈ '+formatCurrencyAmount(euro,'EUR')+')');
  }
  // A lane is evaluated independently. Distinct tariffs for a single EVSE/power
  // are not ranked against each other: their evidence is marked ambiguous.
  function evaluationLanes(evaluation){
    const lanes=new Map();
    for(const item of [evaluation?.best,...(evaluation?.alternatives||[]),...(evaluation?.incomplete||[])]){
      if(!item)continue;
      const category=offerPriceCategory(item);
      if(!lanes.has(category))lanes.set(category,[]);
      lanes.get(category).push(item);
    }
    return lanes;
  }
  // Several different tariffs in one lane still give one reliable amount in three cases only.
  function settledLane(offers,sourceOffers,category,retry){
    const rows=offers.map(item=>({item,source:sourceOffers.find(offer=>text(offer?.id||offer?.offerId)===text(item.offerId))}));
    // 1. The tariff published for this very plug prevails over a rule for a whole network or area.
    const exact=rows.filter(row=>text(row.source?.metadata?.verifiedScope||row.source?.verifiedScope)==='exact_evse'&&row.source.evseIds?.length);
    const wide=rows.filter(row=>/^(?:operator_or_network|territorial_network_power)$/u.test(text(row.source?.metadata?.verifiedScope||row.source?.verifiedScope))&&!row.source.evseIds?.length);
    if(exact.length&&wide.length&&exact.length+wide.length===rows.length)return retry(exact.map(row=>row.item));
    // A tariff published for other hours of the day only does not apply now.
    const now=offers.filter(item=>text(item.result?.reason)!=='no_matching_time_rule');
    if(now.length&&now.length<offers.length&&now.every(pricedItem)&&new Set(rows.map(row=>text(row.source?.metadata?.source||row.source?.source))).size===1)return retry(now);
    if(!offers.every(pricedItem))return null;
    const diagnostics=offers.map(item=>({offerId:text(item.offerId),reason:''}));
    const cents=value=>num(value)==null?null:Math.round(Number(value)*100);
    // 2. Whichever tariff applies, this session costs the same.
    if(new Set(offers.map(item=>JSON.stringify([text(item.currency),cents(item.total),item.congestion?.available?cents(item.congestion.totalWithoutCongestion):null]))).size===1)
      return{status:'priced',item:offers[0],offers,diagnostics};
    // 3. One operator page gives one price per way of paying (application, card…): the driver chooses.
    const pages=new Set(rows.map(row=>text(row.source?.metadata?.source||row.source?.source))),ways=new Set(offers.map(item=>text(item.provider)));
    if(category==='direct'&&pages.size===1&&!pages.has('')&&ways.size===offers.length&&!ways.has('')){
      const ordered=[...offers].sort((a,b)=>Number(a.total)-Number(b.total));
      return{status:'priced',item:ordered[0],offers,otherWays:ordered.slice(1),diagnostics};
    }
    return null;
  }
  // Every tariff published for this plug has its amount, but nothing says which one applies: both ends are shown, and neither is ranked.
  function publishedSpan(offers){
    const ordered=offers.every(pricedItem)&&new Set(offers.map(item=>text(item.currency))).size===1?[...offers].sort((a,b)=>Number(a.total)-Number(b.total)):[];
    return ordered.length>1?{low:ordered[0],high:ordered.at(-1)}:null;
  }
  const spanLabel=(span,fxRates,station)=>displayAmount(span.low,fxRates,station)+' à '+displayAmount(span.high,fxRates,station);
  function tariffLaneState(evaluation,station,category,laneOffers){
    const offers=laneOffers??evaluationLanes(evaluation).get(category)??[];
    if(!offers.length){
      if(!station?.unparsedOffers?.length)return{status:'missing',item:null,offers:[],diagnostics:[]};
      const evseIds=new Set((station?.evses||[]).map(evse=>text(evse.id)).filter(Boolean));
      const connectorIds=new Set((station?.evses||[]).flatMap(evse=>(evse.connectors||[]).map(c=>text(c.id))).filter(Boolean));
      const pending=(station?.unparsedOffers||[]).filter(raw=>{
        const lane=text(raw.channel).toLowerCase();
        const scope=raw.scope||{};
        return lane===category&&evseIds.has(text(scope.evseId))&&
          (!scope.connectorId||connectorIds.has(text(scope.connectorId)))&&raw.calculationStatus==='not_evaluated';
      }).map(raw=>({offerId:raw.id,provider:raw.channel,reason:'raw_candidate_not_evaluated'}));
      return pending.length?{status:'unresolved',item:null,offers:pending,
        diagnostics:pending.map(offer=>({offerId:offer.offerId,reason:offer.reason}))}
        :{status:'missing',item:null,offers:[],diagnostics:[]};
    }
    const sourceOffers=station?.offers||[];
    if(offers.every(item=>item.incompletePricingReason==='energy_price_not_published'))
      return{status:'missing',item:null,offers,diagnostics:[]};
    let localEvseIds;
    const diagnostics=offers.map(item=>({offerId:text(item.offerId),reason:text(item.result?.reason||item.incompletePricingReason||'')}));
    if(offers.some(item=>/ambig/i.test(text(item.result?.reason))||sourceOffers.some(offer=>{
      if(text(offer?.id||offer?.offerId)!==text(item.offerId)||offer?.metadata?.tariffAmbiguous!==true)return false;
      const conflicted=offer.metadata.ambiguousPdcIds;
      if(!Array.isArray(conflicted))return true;
      localEvseIds??=new Set((station?.evses||[]).flatMap(evse=>[text(evse.id),text(evse.evseId),...(evse.aliases||[]).map(text),...(evse.pdcIds||[]).map(text)]).filter(Boolean));
      return conflicted.some(id=>localEvseIds.has(text(id)));
    })))return{status:'ambiguous',item:null,offers,diagnostics};
    if(offers.length===1){
      const item=offers[0];
      return pricedItem(item)?{status:'priced',item,offers,diagnostics}:{status:'unresolved',item:null,offers,diagnostics};
    }
    const descriptions=new Set();
    for(const item of offers){
      const source=sourceOffers.find(offer=>text(offer?.id||offer?.offerId)===text(item.offerId));
      const unresolved=item.comparable===false||item.result?.complete===false||num(item.total)==null;
      const signature=JSON.stringify({
        currency:text(item.currency),total:unresolved?null:Math.round(Number(item.total)*1e6)/1e6,
        pricing:source?.pricing||item.result?.matchedRule||null,
        reason:unresolved?text(item.result?.reason||item.incompletePricingReason||'unresolved'):null
      });
      descriptions.add(signature);
    }
    if(descriptions.size>1)return settledLane(offers,sourceOffers,category,exact=>tariffLaneState(evaluation,station,category,exact))||{status:'ambiguous',item:null,offers,diagnostics,span:publishedSpan(offers)};
    const priced=offers.find(pricedItem);
    if(priced)return{status:'priced',item:priced,offers,diagnostics};
    return{status:'unresolved',item:null,offers,diagnostics};
  }

  function congestionLaneKey(station,evaluation,category){
    const evseIds=(station?.evses||[]).flatMap(evse=>[text(evse.id),...(evse.connectors||[]).map(c=>text(c.id))]).filter(Boolean).sort();
    return JSON.stringify([text(station?.id||station?.canonicalId||station?.stationId),evseIds,text(evaluation?.chargingConnectorId),text(category)]);
  }
  function congestionAdjustedTotal(item,key,include=congestionSelections.get(key)!==false){
    if(!item)return null;
    if(item.congestion?.available&&!include&&num(item.congestion.totalWithoutCongestion)!=null)return num(item.congestion.totalWithoutCongestion);
    return num(item.total);
  }
  function adjustedItem(item,key,km,include){
    const total=congestionAdjustedTotal(item,key,include);
    if(!item||total==null||total===num(item.total))return item;
    return {...item,total,costPerRecoveredKm:km>0?total/km:null,
      result:{...item.result,totalEur:item.congestion.sourceCurrencyTotalWithout}};
  }
  function congestionKeys(card,subs){
    const keys=new Set();
    for(const group of card.powerGroups)for(const row of group.variants)for(const pdc of row.pdcEntries){
      const scoped={...row.station,evses:pdc.evses};
      for(const lane of cardLanes(subs)){
        const {item,status}=tariffLaneState(row.evaluation,scoped,lane);
        if(status==='priced'&&item?.congestion?.available&&num(item.congestion.totalWithoutCongestion)!=null)
          keys.add(congestionLaneKey(scoped,row.evaluation,lane));
      }
    }
    return [...keys];
  }
  const visibleSearches=new WeakMap();
  function syncCongestionInputs(w){
    const locked=!!w.document.getElementById('simUnplugTime')?.value;
    for(const el of w.document.querySelectorAll('#results .v9-card-congestion,#results .v9-congestion-toggle')){
      el.disabled=locked;
      if(el.matches('.v9-card-congestion'))el.indeterminate=el.dataset.mixed==='true';
    }
  }
  function bindCongestionToggles(w){
    if(w.__TCC_V9_CONGESTION_TOGGLE_BOUND__)return;
    w.__TCC_V9_CONGESTION_TOGGLE_BOUND__=true;
    const end=w.document.getElementById?.('simUnplugTime');
    const global=w.document.getElementById?.('v9GlobalCongestion');
    const lock=()=>{
      if(global){
        global.disabled=!!end?.value;
        global.closest('label').hidden=global.disabled;
      }
      syncCongestionInputs(w);
    };
    end?.addEventListener?.('input',lock);end?.addEventListener?.('change',lock);
    if(global){
      lock();
      global.addEventListener('change',async()=>{
        if(end?.value||!visibleSearches.has(w))return;
        global.disabled=true;
        try{await w.compare();}finally{lock();}
      });
    }
    w.document.addEventListener('click',event=>{
      const control=event.target?.closest?.('.v9-card-congestion');
      const el=control?.closest('.v9-result-card'),view=visibleSearches.get(w);
      if(!el||!view)return;
      if(end?.value||view.locked){event.preventDefault();return;}
      view.preview(el,control.checked);
    });
    w.document.addEventListener('click',event=>{
      const button=event.target?.closest?.('.v9-congestion-toggle');if(!button||button.closest('.v9-result-card')||end?.value)return;
      const key=button.dataset.v9CongestionKey;
      if(!key)return;
      const currentlyIncluded=congestionSelections.get(key)!==false,newIncluded=!currentlyIncluded;
      congestionSelections.set(key,newIncluded);
      for(const row of w.document.querySelectorAll('.v9-tariff-row')){
        if(row.dataset.v9CongestionKey!==key)continue;
        row.dataset.v9EffectiveTotal=newIncluded?row.dataset.v9IncludedTotal:row.dataset.v9ExcludedTotal;
        const amount=row.querySelector('.v9-lane-amount');
        if(amount)amount.textContent=newIncluded?row.dataset.v9IncludedAmount:row.dataset.v9ExcludedAmount;
        const toggle=row.querySelector('.v9-congestion-toggle');
        if(toggle){toggle.setAttribute('aria-pressed',String(newIncluded));toggle.textContent=newIncluded?'Congestion incluse':'Congestion exclue';}
      }
      for(const host of w.document.querySelectorAll('.v9-tariffs')){
        const priced=[...host.querySelectorAll('.v9-tariff-row[data-v9-effective-total]')]
          .filter(el=>num(el.dataset.v9EffectiveTotal)!=null)
          .sort((a,b)=>num(a.dataset.v9EffectiveTotal)-num(b.dataset.v9EffectiveTotal));
        const best=priced[0]||null;
        for(const row of host.querySelectorAll('.v9-tariff-row')){
          const selected=row===best;
          row.classList.toggle('v9-best-tariff',selected);
          row.style.borderColor=selected?'#fff':'#343a42';
          row.style.boxShadow=selected?'0 0 0 2px #fff':'none';
          row.style.fontWeight=selected?'800':'normal';
          const heading=row.querySelector('.v9-lane-heading');
          if(heading)heading.textContent=row.dataset.v9LaneLabel+(selected?' · MEILLEUR TARIF':'');
        }
      }
    });
  }
  function feeBreakdown(components={},omitCongestion=false,depth=0){
    const rows=[];
    const add=(key,label,value)=>{
      const amount=num(value);
      if(amount!=null&&amount!==0)rows.push({key,label,amount});
    };
    const cost=value=>typeof value==='object'&&value!==null?
      (value.costEur??value.costGbp??value.totalEur):value;
    for(const [key,label] of [
      ['energy','Énergie'],['powerMinute','Charge selon la puissance délivrée'],['chargingTime','Temps de charge'],
      ['connectionFee','Frais fixes'],['sessionFee','Frais de session'],
      ['connectedTimePerMinute','Temps connecté'],['connectedTimeBlocks','Temps connecté par bloc'],
      ['connectedTimeAfterFree','Temps connecté après franchise'],
      ['connectedTimeInitialTier','Temps connecté par palier'],
      ['connectedTimeComponent','Forfait de connexion'],['parkingTime','Stationnement'],
      ['longConnection','Connexion prolongée'],['idleSupplement','Supplément après charge'],['postCharge','Frais après charge'],
      ['conditionalSessionFees','Frais conditionnels'],['afterMinutes','Frais après seuil']])add(key,label,cost(components[key]));
    if(!omitCongestion)add('congestionTime','Congestion',cost(components.congestionTime));
    add('minimumSession','Complément au minimum de session',components.minimumSession?.topUpEur);
    add('minimumTotal','Complément au minimum de facturation',components.minimumTotal?.topUpEur);
    add('maximumSession','Remise liée au plafond de session',components.maximumSession?.adjustmentEur);
    if(components.energy==null)add('energyTimeline','Énergie',components.energyTimeline?.costEur);
    const supplements=new Set(['minimumSession','minimumTotal','postCharge','conditionalSessionFees','energyTimeline']);
    const hasRuleCharge=()=>rows.some(row=>!supplements.has(row.key));
    if(!hasRuleCharge()&&Array.isArray(components.componentGroups))
      components.componentGroups.forEach((group,index)=>{
        const nested=depth<3&&group?.components?feeBreakdown(group.components,omitCongestion,depth+1):[];
        const subtotal=nested.reduce((sum,row)=>sum+row.amount,0),groupTotal=num(group?.costEur);
        if(nested.length&&groupTotal!=null&&Math.abs(subtotal-groupTotal)<0.02)
          rows.push(...nested.map(row=>({...row,key:'componentGroup'+index+'.'+row.key,
            label:row.label+' (composante '+(index+1)+')'})));
        else add('componentGroup'+index,'Composante tarifaire '+(index+1),groupTotal);
      });
    if(!hasRuleCharge()&&depth<3&&Array.isArray(components.segmentedPricing?.segments)){
      const nested=components.segmentedPricing.segments.flatMap(segment=>
        segment?.components?feeBreakdown(segment.components,omitCongestion,depth+1):[]);
      const subtotal=nested.reduce((sum,row)=>sum+row.amount,0),expected=num(components.segmentedPricing.totalEur);
      if(nested.length&&expected!=null&&Math.abs(subtotal-expected)<0.02){
        const grouped=new Map();
        for(const row of nested){const key=row.key+'|'+row.label,prior=grouped.get(key);
          grouped.set(key,{...row,amount:(prior?.amount||0)+row.amount});}
        rows.push(...grouped.values());
      }
    }
    if(!hasRuleCharge())add('segmentedPricing','Tarif horaire',components.segmentedPricing?.totalEur);
    return rows;
  }
  function sessionCostRows(components,evaluation,total,omitCongestion){
    const rows=feeBreakdown(components,omitCongestion);
    if(num(total)==null)return rows;
    const cents=value=>Math.round(value*100);
    const billed=num(evaluation?.billedEnergyKwh),requested=num(evaluation?.requestedEnergyKwh);
    const energy=rows.filter(row=>/(^|\.)(energy|energyTimeline)$/.test(row.key));
    const fees=rows.filter(row=>!energy.includes(row));
    if(energy.length&&billed>0&&requested!=null&&requested>=0){
      const energyCents=cents(energy.reduce((sum,row)=>sum+row.amount,0));
      const approach=Math.max(0,billed-requested);
      const routeCents=Math.round(energyCents*approach/billed);
      fees.unshift({label:'Énergie demandée',amount:(energyCents-routeCents)/100},
        {label:'Énergie du trajet (au prorata des kWh facturés)',amount:routeCents/100});
    }else fees.unshift(...energy);
    const difference=cents(total)-fees.reduce((sum,row)=>sum+cents(row.amount),0);
    if(difference)fees.push({label:Math.abs(difference)===1?'Écart de ventilation ou d’arrondi':'Part du tarif non ventilée',amount:difference/100});
    fees.push({label:'Total facturé simulé',amount:total});
    return fees;
  }
  const postChargeLabels={
    ac_power_unverified:'La puissance déclarée ne peut pas être celle d’une prise AC : le prix, qui dépend de la durée, n’est pas calculé.',
    conflicting_a2a_post_charge_grace:'Franchise contradictoire après la charge.',
    post_charge_fee_unknown_for_station:'Frais après la charge non confirmés.',
    minute_fee_scope_unknown:'Prix à la minute dont la portée n’est pas précisée : pendant la charge, après, ou les deux.',
    post_charge_duration_required:'Durée après la charge non renseignée.',
    post_charge_grace_required:'Délai avant facturation non renseigné.',
    reve_parking_phase_unverified:'Facturation du stationnement après charge non vérifiée.',
    ambiguous_reve_tariff_window_precedence:'Priorité entre deux règles horaires non confirmée.',
    electra_direct_group_scope_unverified:'Périmètre exact du tarif Electra non confirmé sur toutes les prises de ce groupe.',
    electra_direct_congestion_unverified:'Frais de congestion non vérifiés pour cette offre Electra. Le tarif énergie reste disponible dans le détail.',
    CONGESTION_EXCLUSION_NOT_PROVEN:'Impossible de séparer les frais de congestion pour cette offre.'
  };
  function scenarioEvse(station,item){
    const normalize=value=>text(value).toUpperCase().replace(/[^A-Z0-9]/g,'');
    const identity=normalize(item?.evseId),connector=text(item?.connectorId);
    if(!identity||!connector)return null;
    const matches=(station?.evses||[]).flatMap(e=>(e.connectors||[]).filter(c=>text(c.id)===connector).map(()=>e));
    if(matches.length!==1)return null;
    const e=matches[0];
    return [e.evseId,e.pdcId,e.id,...(e.aliases||[]),...(e.pdcIds||[])].some(value=>normalize(value)===identity)?e:null;
  }
  const chargeOnly=context=>Math.max(context.base,context.minimumTotalEur??0);
  const withoutFee=context=>context?.minuteFee?' hors frais à la minute':' hors frais après charge';
  function scenarioForLane(state,station,lane){
    // Several offers of one provider can cover the plugs of a row at the same price.
    const offers=state.offers||[],item=offers[0],context=item?.postChargeScenario;
    if(new Set(offers.map(offer=>JSON.stringify([text(offer.provider),offer.postChargeScenario||null]))).size!==1)return null;
    const id=text(station?.id||station?.canonicalId||station?.stationId),country=text(station?.countryCode);
    const offer=text(item?.offerId);
    if(!context||!id||!country||!offer||!Number.isFinite(context.base)||context.base<0)return null;
    // An offer without connector identity already belongs to this row's plugs.
    const exact=text(item.connectorId)?scenarioEvse(station,item):station?.evses?.[0],evse=text(exact?.id||exact?.evseId);
    if(!evse)return null;
    return {key:JSON.stringify([country,id,evse,text(item.connectorId),offer,lane]),context};
  }
  function reviewDetails(state,station,category,detail,localConnectors){
    const diagnostics=state.diagnostics||[];
    const isUncertain=state.status==='ambiguous'||state.status==='unresolved';
    const reason=diagnostics.map(d=>d.reason).find(r=>postChargeLabels[r]);
    const scenario=scenarioForLane(state,station,category.id);
    if(!isUncertain&&!scenario)return null;
    const pointIds=[...new Set((station?.evses||[]).flatMap(e=>[...(e.pdcIds||[]),e.officialEvseId||e.evseId||e.id]).map(text).filter(Boolean))];
    const displayName=stationDisplayName(station),sourceName=cleanStationLabel(station?.name);
    const report={station:displayName,sourceStationName:sourceName&&sourceName!==displayName?sourceName:null,stationId:text(station?.id),country:text(station?.countryCode),
      pointIds,connectorIds:[...localConnectors],channel:category.label,
      offers:diagnostics.map(d=>({id:d.offerId,reason:d.reason||'non précisé'})),
      source:text(detail?.metadata?.source||detail?.source||detail?.sourceId)||null,
      sourceDate:text(detail?.metadata?.fetchedAt||detail?.metadata?.validatedAt||detail?.generatedAt)||null};
    return {report,isUncertain,reason,...scenario};
  }
  function renderTariffReview(state,station,category,detail,localConnectors){
    return renderReviewDetails(reviewDetails(state,station,category,detail,localConnectors));
  }
  function renderReviewDetails(review){
    if(!review)return '';
    const {report,isUncertain,reason,context,key}=review;
    const scopeNote=postChargeLabels[reason]||(isUncertain?'Le tarif ou sa portée reste à confirmer pour cette prise.':'');
    return '<div class="v9-tariff-review" style="grid-column:1/-1;font-size:12px;line-height:1.4" data-v9-tariff-uncertain="'+String(isUncertain)+'" data-v9-tariff-report="'+esc(JSON.stringify(report))+'">'+
      (context?'<div class="v9-post-charge-base"><b>Recharge'+withoutFee(context)+' : '+esc(formatCurrencyAmount(chargeOnly(context),context.currency))+'</b>'+
        (isUncertain&&!context.minuteFee?'<div>Supplément après charge : à confirmer.</div>':'')+'</div>':'')+
      (scopeNote?'<p style="margin:3px 0">'+esc(scopeNote)+'</p>':'')+
      (context&&!context.minuteFee?'<details class="v9-post-charge-controls" data-v9-scenario-key="'+esc(key)+'" data-v9-post-charge="'+esc(JSON.stringify(context))+'"><summary>Simuler les frais après charge</summary>'+
        '<div style="display:grid;gap:4px;padding-top:5px"><label><input class="v9-post-charge-include" type="checkbox" checked> Appliquer les frais après charge</label>'+
        '<label>Délai avant frais après la fin de charge (min) <input class="v9-post-charge-grace" type="number" inputmode="decimal" step="any" min="0" max="10080" value="'+esc(context.grace??'')+'" placeholder="À renseigner" style="width:7em;max-width:100%"></label>'+
        (context.reportedGrace?'<small>Valeurs contradictoires : '+esc(context.reportedGrace.join(' / '))+' min.</small>':'')+
        (context.canEnterRate?'<label>Tarif supposé ('+esc(context.currency)+'/min) <input class="v9-post-charge-rate" type="number" inputmode="decimal" step="any" min="0" placeholder="À renseigner" style="width:7em;max-width:100%"></label><small>Hypothèse d’un tarif constant, sans plage horaire.</small>':'')+
        '<output class="v9-post-charge-result" aria-live="polite">Simulation personnelle, sans effet sur le classement.</output></div></details>':'')+
      '<details class="v9-tariff-report-controls"><summary>Signaler une erreur ou une règle ambiguë</summary>'+
      '<label>Ce qui devrait s’appliquer <textarea class="v9-tariff-report-note" style="width:100%;box-sizing:border-box" rows="2" maxlength="1600" placeholder="Franchise, tarif, lien vers la preuve ou autre détail"></textarea></label>'+
      '<button class="v9-tariff-report-copy" type="button" style="width:auto">Copier le rapport</button>'+
      '<span class="v9-tariff-report-status" aria-live="polite"></span>'+
      '<textarea class="v9-tariff-report-fallback" style="width:100%;box-sizing:border-box" rows="5" aria-label="Rapport à copier" readonly hidden></textarea></details></div>';
  }

  function tariffReviewReport(report,note,assumptions=null){
    return ['TCC V9 · Signalement tarifaire', 'Station : '+[report.station,report.stationId,report.country].filter(Boolean).join(' · '),
      ...(report.sourceStationName?['Nom dans la source : '+report.sourceStationName]:[]),
      'Points de charge : '+(report.pointIds.join(', ')||'non identifiés'),
      'Prises : '+(report.connectorIds.join(', ')||'non identifiées'),'Canal : '+report.channel,
      'Offres : '+(report.offers.map(o=>o.id+' ('+o.reason+')').join(', ')||'aucune offre identifiée'),
      'Source : '+([report.source,report.sourceDate].filter(Boolean).join(' · ')||'non renseignée'),
      ...(assumptions?['Simulation personnelle : '+JSON.stringify(assumptions)]:[]),
      'Précisions : '+text(note).slice(0,1600)].join('\n');
  }
  function sortScenarioRows(rows){
    const sort=(a,b,key)=>a.currency.localeCompare(b.currency)||a[key]-b[key]||a.index-b.index;
    return{
      estimated:rows.filter(r=>Number.isFinite(r.estimate)).sort((a,b)=>sort(a,b,'estimate')),
      pending:rows.filter(r=>!Number.isFinite(r.estimate)&&Number.isFinite(r.base)).sort((a,b)=>sort(a,b,'base')),
      withoutBase:rows.filter(r=>!Number.isFinite(r.estimate)&&!Number.isFinite(r.base))
    };
  }
  const scenarioBoards=new WeakMap();
  const scenarioPageSize=20;
  function collectScenarioReviews(variants,selected,byKey){
    for(const row of variants){
      if(!row.evaluation?.incomplete?.some(item=>item.postChargeScenario))continue;
      const lanes=evaluationLanes(row.evaluation);
      for(const lane of cardLanes(selected)){
        const items=lanes.get(lane);
        if(!items?.[0]?.postChargeScenario||items.length>1&&text(items[0].connectorId))continue;
        const item=items[0];
        const exact=text(item.connectorId)?scenarioEvse(row.station,item):row.station?.evses?.[0];
        if(!exact)continue;
        const station={...row.station,evses:[exact]};
        const state=tariffLaneState(row.evaluation,station,lane,items);
        if(state.status!=='unresolved'&&state.status!=='ambiguous')continue;
        const category={id:lane,label:lane==='direct'?'Direct':lane==='electra'?'Electra':lane==='electroverse'?'Electroverse':text(item.provider)||text(item.subscriptionId)};
        const source=(station.offers||[]).find(o=>text(o.id||o.offerId)===text(item.offerId));
        const review=reviewDetails(state,station,category,source,new Set([text(item.connectorId)]));
        if(!review?.key)continue;
        const previous=byKey.get(review.key);
        if(!byKey.has(review.key))byKey.set(review.key,review);
        else if(previous&&JSON.stringify(previous.context)!==JSON.stringify(review.context))byKey.set(review.key,null);
      }
    }
  }
  function scenarioRows(board){
    return [...board.reviews.values()].map((review,index)=>{
      const {key,report,context}=review;
      const saved=board.assumptions.get(key),estimate=saved?.result;
      return {index,key,label:[report.station,report.pointIds[0],report.connectorIds[0],report.channel].filter(Boolean).join(' · '),
        currency:context.currency,base:chargeOnly(context),
        estimate:estimate?.complete?estimate.total:null,excludesFee:saved?.state.include===false};
    });
  }
  function renderScenarioRanking(w){
    const results=w.document.getElementById?.('results'),output=results?.querySelector('.v9-scenario-ranking-list');
    const board=results&&scenarioBoards.get(results);
    if(!output||!board)return;
    const ranked=sortScenarioRows(scenarioRows(board)),panel=output.closest('details');
    if(panel)panel.hidden=!(ranked.estimated.length||ranked.pending.length);
    const group=(title,recs,key)=>{
      if(!recs.length){board.pages[key]=0;return '';}
      const page=board.pages[key]=Math.max(0,Math.min(board.pages[key],Math.ceil(recs.length/scenarioPageSize)-1));
      const first=page*scenarioPageSize,shown=recs.slice(first,first+scenarioPageSize);
      return '<section><h4>'+esc(title)+' ('+recs.length+')</h4><ol start="'+(first+1)+'">'+shown.map(row=>
        '<li><button type="button" class="v9-scenario-open" data-v9-scenario-key="'+esc(row.key)+'" style="width:auto;max-width:100%;overflow-wrap:anywhere">'+esc(row.label)+'</button>'+
        ' · '+esc(formatCurrencyAmount(row[key],row.currency))+(key==='estimate'&&row.excludesFee?' hors frais après charge':'')+'</li>').join('')+'</ol>'+
        (first>0||first+shown.length<recs.length?'<nav aria-label="'+esc(title)+'">'+
          (first>0?'<button type="button" class="v9-scenario-page" data-group="'+key+'" data-delta="-1">Précédentes</button>':'')+
          (first+shown.length<recs.length?'<button type="button" class="v9-scenario-page" data-group="'+key+'" data-delta="1">Suivantes</button>':'')+'</nav>':'')+'</section>';
    };
    output.innerHTML=group('Estimations personnelles',ranked.estimated,'estimate')+
      group('À compléter : prix de base seul',ranked.pending,'base');
  }
  function bindTariffReviews(w){
    if(w.__TCC_V9_TARIFF_REVIEW_BOUND__)return;
    w.__TCC_V9_TARIFF_REVIEW_BOUND__=true;
    const controls=form=>({include:form.querySelector('.v9-post-charge-include')?.checked===true,
      graceMinutes:num(form.querySelector('.v9-post-charge-grace')?.value),
      ratePerMinute:num(form.querySelector('.v9-post-charge-rate')?.value)});
    const getBoard=()=>{const results=w.document.getElementById?.('results');return results&&scenarioBoards.get(results);};
    const restore=(form,state)=>{
      const include=form.querySelector('.v9-post-charge-include'),grace=form.querySelector('.v9-post-charge-grace'),rate=form.querySelector('.v9-post-charge-rate');
      if(include)include.checked=state.include;
      if(grace)grace.value=state.graceMinutes??'';
      if(rate)rate.value=state.ratePerMinute??'';
    };
    const refresh=(form,save=false)=>{
      const context=JSON.parse(form.dataset.v9PostCharge),key=form.dataset.v9ScenarioKey,board=getBoard();
      const prior=board?.assumptions.get(key);
      if(!save&&prior)restore(form,prior.state);
      const state=controls(form),result=w.TCCV9SessionEngine?.simulatePostChargeScenario(context,state);
      for(const field of form.querySelectorAll('input[type="number"]'))field.disabled=!state.include;
      const out=form.querySelector('.v9-post-charge-result');
      if(!out)return;
      const message={post_charge_grace_required:'Indique un délai après la fin de charge (0 à 10 080 min).',
        post_charge_rate_required:'Indique le tarif supposé par minute.'}[result?.reason]||'Simulation indisponible pour ces conditions.';
      out.textContent=result?.complete?'Simulation personnelle : '+formatCurrencyAmount(result.total,result.currency)+
        (state.include?' (dont '+formatCurrencyAmount(result.postCharge,result.currency)+' après charge)':' (hors frais après charge)')+
        ' · Hors classement vérifié.':message;
      if(save&&key&&board){
        board.assumptions.set(key,{state,result});
        for(const other of w.document.querySelectorAll('.v9-post-charge-controls[open]')){
          if(other!==form&&other.dataset.v9ScenarioKey===key)refresh(other);
        }
        renderScenarioRanking(w);
      }
    };
    w.document.addEventListener('change',event=>{
      const form=event.target?.closest?.('.v9-post-charge-controls');if(form)refresh(form,true);
    });
    w.document.addEventListener('toggle',event=>{
      if(event.target?.matches?.('.v9-post-charge-controls[open]'))refresh(event.target);
    },true);
    w.document.addEventListener('click',async event=>{
      const page=event.target?.closest?.('.v9-scenario-page'),open=event.target?.closest?.('.v9-scenario-open');
      if(page||open){
        const board=getBoard(),results=w.document.getElementById('results');
        if(!board)return;
        if(page){
          const group=page.dataset.group;
          if(!['base','estimate'].includes(group))return;
          board.pages[group]+=Number(page.dataset.delta);
          renderScenarioRanking(w);
          results.querySelector('.v9-scenario-ranking-list')?.focus({preventScroll:true});
          return;
        }
        const review=board.reviews.get(open.dataset.v9ScenarioKey);
        const editor=results.querySelector('.v9-scenario-editor');
        if(!editor||!review)return;
        editor.innerHTML='<h4>'+esc([review.report.station,review.report.connectorIds[0],review.report.channel].join(' · '))+'</h4>'+renderReviewDetails(review);
        const form=editor.querySelector('.v9-post-charge-controls');
        form.open=true;
        refresh(form);
        form.querySelector('summary')?.focus();
        return;
      }
      const button=event.target?.closest?.('.v9-tariff-report-copy');if(!button)return;
      const host=button.closest('.v9-tariff-review'),form=host.querySelector('.v9-post-charge-controls');
      const report=tariffReviewReport(JSON.parse(host.dataset.v9TariffReport),
        host.querySelector('.v9-tariff-report-note')?.value,form?.open?controls(form):null);
      const status=host.querySelector('.v9-tariff-report-status');
      try{await w.navigator.clipboard.writeText(report);status.textContent=' Rapport copié. Aucun envoi automatique.';}
      catch(_){const fallback=host.querySelector('.v9-tariff-report-fallback');fallback.hidden=false;fallback.value=report;
        fallback.focus();fallback.select();status.textContent=' Rapport prêt à copier.';}
    });
  }

  // True when a complete price bills nothing for the time spent plugged in after the charge.
  const nothingAfterCharge=costs=>costs.length>0&&!costs.some(row=>/connectedTime|parkingTime|longConnection|idleSupplement|postCharge|afterMinutes|conditionalSessionFees|segmentedPricing|componentGroup\d+$/.test(row.key));
  // Minutes still plugged in once the battery has reached its target, when the driver gave an unplugging time.
  const afterCharge=(plan,arrival)=>Math.max(0,(num(arrival?.stayMinutes)??0)-(num(plan?.chargingMinutes)??Infinity));
  function renderTariffs(evaluation,station,fxRates={},selectedSubscriptionIds=[],locked=false,include,idleMinutes=0){
    const evaluated=[evaluation?.best,...(evaluation?.alternatives||[]),...(evaluation?.incomplete||[])].filter(Boolean);
    const subs=[...new Set((selectedSubscriptionIds||[]).map(text).filter(Boolean))];
    const subscriptionNames=new Map(evaluated.filter(item=>text(item.subscriptionId)).map(item=>[text(item.subscriptionId),text(item.provider)||text(item.subscriptionId)]));
    const categories=[
      {id:'direct',label:'Direct',color:'#f4a64a'},
      ...subs.map(id=>({id:'subscription:'+id,label:ELECTRA_PLUS_PLANS.find(plan=>plan.id===id)?.label||subscriptionNames.get(id)||id,color:'#f5d6a1',subscription:true})),
      {id:'electra',label:'Electra',color:'#74d7ec'},
      {id:'electroverse',label:'Electroverse',color:'#c9b3f4'}
    ];
    const states=new Map(categories.map(category=>[category.id,tariffLaneState(evaluation,station,category.id)]));
    // A subscription held elsewhere says nothing here: only the plugs it covers show it.
    const shown=categories.filter(category=>!category.subscription||states.get(category.id).status!=='missing');
    const bestId=categories.filter(category=>states.get(category.id)?.status==='priced')
      .sort((a,b)=>congestionAdjustedTotal(states.get(a.id).item,congestionLaneKey(station,evaluation,a.id),include)-congestionAdjustedTotal(states.get(b.id).item,congestionLaneKey(station,evaluation,b.id),include))[0]?.id||null;
    return'<div class="v9-tariffs" role="list" aria-label="Tarifs indépendants par borne et puissance" style="display:grid;gap:6px;margin-top:8px">'+shown.map(category=>{
      const state=states.get(category.id),item=state.item,best=category.id===bestId,key=congestionLaneKey(station,evaluation,category.id);
      const hasCongestion=!locked&&state.status==='priced'&&item?.congestion?.available&&num(item?.congestion?.totalWithoutCongestion)!=null;
      const including=include??(congestionSelections.get(key)!==false);
      const total=hasCongestion&&!including?item.congestion.totalWithoutCongestion:item?.total;
      const displayItem=hasCongestion&&!including?{...item,total,result:{...item.result,totalEur:item.congestion.sourceCurrencyTotalWithout}}:item;
      const calculated=value=>'Prix calculé · '+displayAmount(value,fxRates,station);
      const localEvses=new Set((station?.evses||[]).map(e=>text(e.id))),localConnectors=new Set((station?.evses||[]).flatMap(e=>(e.connectors||[]).map(c=>text(c.id))));
      const rawPending=state.status==='priced'?(station?.unparsedOffers||[]).filter(raw=>raw.calculationStatus==='not_evaluated'&&text(raw.channel).toLowerCase()===category.id&&localEvses.has(text(raw.scope?.evseId))&&(!raw.scope?.connectorId||localConnectors.has(text(raw.scope.connectorId)))):[];
      const verifiedBase=scenarioForLane(state,station,category.id);
      const amount=state.status==='priced'?calculated(displayItem)
        :state.status==='missing'?'Prix non disponible':verifiedBase?formatCurrencyAmount(chargeOnly(verifiedBase.context),verifiedBase.context.currency)+withoutFee(verifiedBase.context):state.span?spanLabel(state.span,fxRates,station):'Tarif incalculable';
      const stateExplanation=state.status==='missing'?'Aucune offre exploitable trouvée pour cette voie tarifaire et ce PDC.':
        state.span?'Plusieurs prix sont publiés ici, sans dire lequel s’applique à cette prise. Aucun n’entre dans le classement.':
        state.status!=='priced'&&!verifiedBase?'Offre identifiée, mais les conditions ne permettent pas un calcul fiable.':'';
      const congestionAttr=hasCongestion?' data-v9-congestion-key="'+esc(key)+'" data-v9-included-total="'+esc(item.total)+'" data-v9-excluded-total="'+esc(item.congestion.totalWithoutCongestion)+'" data-v9-included-amount="'+esc(calculated(item))+'" data-v9-excluded-amount="'+esc(calculated({...item,total:item.congestion.totalWithoutCongestion,result:{...item.result,totalEur:item.congestion.sourceCurrencyTotalWithout}}))+'"':'';
      const totalAttr=state.status==='priced'&&num(total)!=null?' data-v9-effective-total="'+esc(total)+'"':'';
      const names=[...new Set((state.otherWays?[item]:state.offers).map(offer=>text(offer.provider)).filter(Boolean))];
      const otherWays=(state.otherWays||[]).map(other=>text(other.provider)+' : '+displayAmount(other,fxRates,station)).join(' · ');
      const displayedOffer=item||(state.offers.length===1?state.offers[0]:null);
      const detail=displayedOffer&&station?.offers?.find(offer=>text(offer?.id||offer?.offerId)===text(displayedOffer.offerId));
      const rateLabels=detail?appliedTariffRateLabels(item,detail):[];
      const label=names.join(', ')+(state.status==='priced'&&rateLabels.length?' · '+rateLabels.join(' · '):'');
      const fullLabels=displayedOffer?.incompletePricingReason==='energy_price_not_published'?['Prix de l’énergie non publié. La gratuité n’est pas confirmée.']:detail?tariffRateLabels(detail):[];
      const source=text(detail?.metadata?.source||detail?.source||detail?.sourceId);
      const sourceDate=text(detail?.metadata?.fetchedAt||detail?.metadata?.collectedAt||detail?.metadata?.validatedAt||detail?.generatedAt);
      const billed=item?.result?.components||{};
      const costs=state.status==='priced'&&item?.result?.complete===true?
        sessionCostRows(billed,evaluation,displayItem.result.totalEur,hasCongestion&&!including):[];
      const feeRows=costs
          .map(row=>'<div>'+esc(row.label)+' : '+esc(formatCurrencyAmount(row.amount,item.currency||detail?.currency||'EUR'))+'</div>').join('');
      const idleNote=idleMinutes>=1&&nothingAfterCharge(costs)?'<span class="v9-idle-note" style="grid-column:1/-1;font-size:12px;line-height:1.4">Après la charge : encore '+esc(formatMinutes(idleMinutes))+' branché, rien de plus à payer d’après ce tarif.'+
        (costs.some(row=>/(^|\.)chargingTime$/.test(row.key))?' Le prix à la minute compte seulement pendant la charge.':'')+'</span>':'';
      const preauthorisation=billed.guestPreAuthorisation;
      const preauthorisationAmount=preauthorisation?.includedInTotal===false?
        num(preauthorisation.amountGbp??preauthorisation.amountEur):null;
      const preauthorisationRow=state.status==='priced'&&preauthorisationAmount!=null?
        '<div>Préautorisation non facturée : '+esc(formatCurrencyAmount(preauthorisationAmount,
          preauthorisation.amountGbp!=null?'GBP':'EUR'))+'</div>':'';
      const history=detail?'<details class="v9-tariff-detail" style="grid-column:1/-1;font-size:12px"><summary>Détail du tarif · '+esc(category.label)+'</summary>'+
        (fullLabels.length?'<div>Grilles et conditions : '+esc(fullLabels.join(' · '))+'</div>':'')+
        (detail.provider==='Electra'&&detail.pricing?.priceSelectionBasis==='session_start_local_time'&&fullLabels.some(label=>label.includes('–'))?'<div>Prix du kWh fixé au début de la recharge. La grille peut changer chaque semaine. Vérifiez le prix dans l’application Electra avant de brancher.</div>':'')+
        (item?.result?.priceSelectionBasis==='highest_charging_rate'?'<div>Duferco applique à toute la recharge le tarif le plus élevé des créneaux de charge traversés.</div>':'')+
        (detail.provider==='ENDESA X WAY, S.L.'&&item?.result?.priceSelectionBasis==='session_start_local_time'?'<div>Tarif du connecteur fixé au début de la recharge, selon l’heure locale.</div>':'')+
        feeRows+preauthorisationRow+
        (billed.powerMinute?.estimatedFromChargeCurve?'<div>Estimation selon la courbe de charge du véhicule ; la puissance réellement délivrée peut varier.</div>':'')+
        (source?'<div>Source : '+esc(source)+'</div>':'')+(sourceDate?'<div>Date de la donnée tarifaire : '+esc(sourceDateLabel(sourceDate))+'</div>':'')+
        '<div>Offre : '+esc(detail.id||item?.offerId||'')+'</div></details>':'';
      return'<div class="v9-tariff-row'+(best?' v9-best-tariff':'')+'" role="listitem" data-v9-lane-label="'+esc(category.label)+'" data-v9-tariff-state="'+esc(state.status)+'"'+totalAttr+congestionAttr+' style="display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:3px 10px;padding:8px 10px;border:1px solid '+(best?'#fff':'#343a42')+';border-radius:8px;background:'+category.color+';color:#15171b;min-width:0;'+(best?'font-weight:800;box-shadow:0 0 0 2px #fff':'')+'">'+
        '<strong class="v9-lane-heading" style="font-size:14px;line-height:1.3">'+esc(category.label)+(best?' · MEILLEUR TARIF':'')+'</strong>'+
        '<span style="font-size:15px;line-height:1.3;text-align:right"><span class="v9-lane-amount">'+esc(amount)+'</span></span>'+
        (hasCongestion&&include==null?'<button type="button" class="v9-congestion-toggle" data-v9-congestion-key="'+esc(key)+'" aria-pressed="'+String(including)+'" title="Basculer les frais de congestion pour cette offre seulement" style="grid-column:1/-1;justify-self:end;background:#fff;color:#15171b;border:1px solid #555;border-radius:6px;padding:4px 8px;min-height:32px;font-size:12px;width:auto;cursor:pointer">'+(including?'Congestion incluse':'Congestion exclue')+'</button>':'')+
        (hasCongestion?'<span style="grid-column:1/-1;font-size:11px;line-height:1.3">À partir de '+esc(item.congestion.thresholdSoc)+' % de batterie'+(item.congestion.thresholdSource==='default_soc80'?' (hypothèse V9)':' (source)')+' · '+esc(num(item.congestion.minutes)?.toFixed(1)||'—')+' min au-delà du seuil</span>':'')+
        (label?'<span style="grid-column:1/-1;font-size:12px;line-height:1.3;opacity:.8;overflow-wrap:anywhere">'+esc(label)+(category.subscription?' · abonnement':'')+'</span>':'')+
        (otherWays?'<span class="v9-other-ways" style="grid-column:1/-1;font-size:12px;line-height:1.4">Autre moyen de paiement · '+esc(otherWays)+'</span>':'')+
        (detail?.metadata?.electraDirectCongestionUnverified===true?'<span class="v9-tariff-explanation" style="grid-column:1/-1;font-size:12px;line-height:1.4">Frais de congestion non vérifiés ; le prix énergie est confirmé, aucun total incluant une congestion possible ne sera calculé.</span>':'')+
        (stateExplanation?'<span class="v9-tariff-explanation" style="grid-column:1/-1;font-size:12px;line-height:1.4">'+esc(stateExplanation)+'</span>':'')+
        (rawPending.length?'<span class="v9-raw-offers-notice" style="grid-column:1/-1;font-size:12px;line-height:1.4">Tarif incalculable · '+rawPending.length+' autre(s) offre(s) brute(s) conservée(s) pour ce PDC, sans montant simulé.</span>':'')+
        idleNote+history+renderTariffReview(state,station,category,detail,localConnectors)+
      '</div>';
    }).join('')+'</div>';
  }
  function isTeslaStation(station){
    const operator=text(station?.physicalOperator?.name||station?.operator?.name||station?.operatorName).toLowerCase();
    const provenance=(station?.provenance||station?.sources||[]).map(item=>text(item?.sourceId||item?.id||item)).filter(Boolean);
    return operator.includes('tesla')||provenance.some(id=>/tesla/i.test(id));
  }
  function stationBaseSource(station){
    const operator=text(station?.physicalOperator?.name||station?.operator?.name||station?.operatorName).toLowerCase();
    const provenance=(station?.provenance||station?.sources||[]).map(item=>text(item?.sourceId||item?.id||item)).filter(Boolean);
    if(isTeslaStation(station))return 'TESLA · export Mac';
    const labels={'france-national':'IRVE','spain-reve':'REVE','italy-pun':'PUN','switzerland-national':'Base nationale CH','luxembourg-national':'Listes nationales LU','portugal-national':'Registre national PT','germany-production-snapshot':'Base nationale DE','uk-production-open-feeds':'Open data UK','netherlands-dotnl-national':'DOT-NL','belgium-nap-national':'NAP Belgique','morocco-evgo-native':'EVgo MA','morocco-fastvolt-public':'FastVolt MA','morocco-kilowatt-public':'Kilowatt MA','morocco-totalenergies-hosts':'TotalEnergies MA'};
    const canonicalLabels={'FR:ionity_direct':'IONITY Direct · FR','GB:ionity_direct':'IONITY Direct · UK','IT:ionity_direct':'IONITY Direct · IT','DE:ionity_direct':'IONITY Direct · DE','FR:belib_stations':'Belib · FR','IT:atlante_direct':'Atlante Direct · IT','CH:swiss_integration':'Base intégrée CH'};
    const found=provenance.map(id=>labels[id]||canonicalLabels[id]||canonicalLabels[id.replace(/^prepared:/,'')]).filter(Boolean);
    if(found.length)return[...new Set(found)].join(' · ');
    const canonical=provenance.map(id=>id.replace(/^prepared:/,'')).filter(id=>/^[A-Z]{2}:[a-z0-9_]+$/.test(id));
    if(canonical.length)return[...new Set(canonical)].join(' · ');
    const byCountry={FR:'IRVE',ES:'REVE',IT:'PUN',CH:'Base nationale CH',DE:'Base nationale DE',GB:'Open data UK',MA:'Base CPO Maroc',NL:'DOT-NL',BE:'NAP Belgique',LU:'Listes nationales LU',PT:'Registre national PT'};
    return byCountry[text(station?.countryCode).toUpperCase()]||'Source nationale';
  }
  function renderCostPerKm(row,fxRates={}){
    const evaluation=row?.evaluation,best=inStationCurrency(pricedBest(evaluation),row?.station,fxRates),cost=num(best?.costPerRecoveredKm),km=num(evaluation?.recoveredKm??row?.recoveredKm);
    if(cost==null)return'<div class="small warn">Coût au km récupéré : non calculable</div>';
    return'<div class="small v9-station-cost"><b>'+cost.toLocaleString('fr-FR',{minimumFractionDigits:3,maximumFractionDigits:3})+' '+esc((best?.targetCurrency||'EUR').replace('EUR','€'))+'/km</b>'+(km!=null?' · '+km.toFixed(1).replace('.',',')+' km récupérés':'')+departureBatteryLabel(row?.bestChoice?.row?.plan||row?.plan)+'</div>';
  }
  // Charge reached when the car leaves this charger, from the plan that priced it.
  // A charge cut short by the unplug time is never rounded up to its target.
  function departureSoc(plan){
    const soc=num(plan?.actualTargetSoc);
    if(soc==null||num(plan.chargingMinutes)==null)return null;
    return plan.targetReached===false?Math.floor(soc+1e-6):Math.round(soc);
  }
  function departureBatteryLabel(plan){
    const soc=departureSoc(plan);
    return soc==null?'':' · <b>'+soc+' %</b> de batterie au départ';
  }
  // Each power charges at its own speed, so each gives its own level.
  function powerBatteryLabel(group){
    const levels=(group.variants||[]).map(row=>departureSoc(row.plan)).filter(soc=>soc!=null);
    if(!levels.length)return'';
    const low=Math.min(...levels),high=Math.max(...levels);
    return'<span class="v9-power-battery" title="Batterie au départ de la borne"> · '+(low===high?low:low+' à '+high)+' % au départ</span>';
  }

  // The amount first, its value in euros and any note after it.
  function amountHtml(label){
    const [,amount,euro,note]=/^(?:Prix calculé · )?(.*?)(?: \((≈ [^)]*)\))?((?: · .*)?)$/u.exec(label);
    return'<span class="v9-amount">'+esc(amount)+'</span>'+(euro?' <span class="v9-amount-note">'+esc(euro)+'</span>':'')+
      (note?' <span class="v9-amount-note">'+esc(note.slice(3))+'</span>':'');
  }
  function offerAppliesToEvseGroup(offer,evseTokens,connectorIds){
    const evseIds=(offer?.evseIds||[]).map(text).filter(Boolean),offerConnectorIds=(offer?.connectorIds||[]).map(text).filter(Boolean);
    if(evseIds.length&&![...evseTokens||[]].some(id=>evseIds.includes(text(id))))return false;
    if(offerConnectorIds.length&&![...connectorIds||[]].some(id=>offerConnectorIds.includes(text(id))))return false;
    return true;
  }
  function preparedOfferScope(offer){
    return {offer,id:text(offer.id||offer.offerId)||JSON.stringify(offer),
      evseIds:(offer.evseIds||[]).map(text).filter(Boolean),connectorIds:(offer.connectorIds||[]).map(text).filter(Boolean)};
  }
  function scopeMatches(scope,evseTokens,connectorIds){
    return (!scope.evseIds.length||scope.evseIds.some(id=>evseTokens.has(id)))&&
      (!scope.connectorIds.length||scope.connectorIds.some(id=>connectorIds.has(id)));
  }
  function electraPlusOffers(station,selected=[]){
    if(text(station?.countryCode).toUpperCase()!=='FR'||
       ![text(station?.physicalOperator?.id),text(station?.physicalOperator?.name)].some(value=>value.toLowerCase()==='electra'))return[];
    const bases=(station.offers||[]).filter(offer=>text(offer.id).startsWith('electra-direct-exact:')&&
      text(offer.kind)==='direct'&&text(offer.currency).toUpperCase()==='EUR'&&
      offer.metadata?.verified===true&&!offer.metadata?.tariffAmbiguous&&!offer.metadata?.incompletePricingReason);
    // Two tariffs at one station: each one needs its own sockets, or its own kind of connector.
    const apart=(a,b)=>['evseIds','connectorKinds'].some(key=>a[key]?.length&&b[key]?.length&&!a[key].some(value=>b[key].includes(value)));
    return bases.filter(base=>bases.every(other=>other===base||apart(base,other))).flatMap(base=>electraPlusOffer(base,selected));
  }
  function electraPlusOffer(base,selected){
    const list=pricing=>pricing?.type==='rules'?[pricing]:pricing?.componentGroups;
    const groups=list(base.pricing);
    if(!Array.isArray(groups)||!groups.length)return[];
    return ELECTRA_PLUS_PLANS.filter(plan=>selected.includes(plan.id)).flatMap(plan=>{
      const pricing=JSON.parse(JSON.stringify(base.pricing));let energyRules=0;
      for(const group of list(pricing)){
        if(!Array.isArray(group.rules)||!group.rules.length)return[];
        for(const rule of group.rules){
          const price=num(rule.pricePerKwh);
          if(price==null)continue; // Other OCPI elements (for example congestion) keep their original rate.
          if(price<plan.discountPerKwhEur)return[];
          rule.pricePerKwh=Math.round((price-plan.discountPerKwhEur)*1e6)/1e6;
          energyRules++;
        }
      }
      if(!energyRules)return[];
      return[{...base,id:base.id+':'+plan.id,kind:'subscription',subscriptionId:plan.id,
        pricing,metadata:{...base.metadata,source:'Electra+ official France terms',
          sourceUrl:'https://www.go-electra.com/fr/electra-plus/',baseOfferId:base.id,
          discountPerKwhEur:plan.discountPerKwhEur,monthlyFeeEur:plan.monthlyFeeEur,
          validationDate:'2026-10-13'}}];
    });
  }

  function isElectraDirectScopedOffer(offer){
    return offer?.metadata?.electraDirectCongestionUnverified===true&&
      offer?.sourceId==='france-electra-direct-exact'&&text(offer.provider)==='Electra'&&
      text(offer.id).startsWith('electra-direct-exact:')&&['direct','subscription'].includes(text(offer.kind));
  }
  // Existing national rows can aggregate different PDC IDs at one power.
  // Partition only a reviewed Electra DIRECT scope that cuts such a group.
  // Keep the original connector identity and config alias; no invented PDC,
  // no propagation to its sibling, and no edits to other offer contents.
  function partitionElectraDirectPdcGroups(station){
    const marked=(station.offers||[]).filter(isElectraDirectScopedOffer);
    if(station.countryCode!=='FR'||!marked.length)return station.evses||[];
    return (station.evses||[]).flatMap(evse=>{
      const ids=(evse.pdcIds||[]).map(text).filter(Boolean);
      if(ids.length<2||new Set(ids).size!==ids.length||num(evse.stalls)!==ids.length)return [evse];
      const groups=new Map();
      for(const id of ids){
        const tokens=new Set([id,'irve-pdc:'+id]);
        const key=marked.filter(o=>(o.evseIds||[]).some(v=>tokens.has(text(v)))).map(o=>text(o.id)).sort().join('|');
        const group=groups.get(key)||[];group.push(id);groups.set(key,group);
      }
      if(groups.size<=1||![...groups.keys()].some(Boolean))return[evse];
      const originalId=text(evse.id||evse.evseId);
      if(!originalId)return[evse];
      // Never retain an alias that refers to a different PDC in this same
      // aggregate. Configuration identity is still available for existing
      // station/connector-scoped offers.
      return pdcParts(evse,ids,[...groups.values()],originalId,':edirect:');
    });
  }
  function pdcParts(evse,ids,groups,originalId,mark){
    const allPdc=new Set(ids.flatMap(id=>[id,'irve-pdc:'+id]));
    const shared=(evse.aliases||[]).map(text).filter(a=>!allPdc.has(a));
    return groups.map(group=>{
      const local=new Set(group.flatMap(id=>[id,'irve-pdc:'+id]));
      const aliases=[...new Set([...shared,originalId,...(evse.aliases||[]).map(text).filter(a=>local.has(a))])];
      const out={...evse,id:originalId+mark+group[0],aliases,pdcIds:group,stalls:group.length};
      // A grouped row's individual identity fields must not select a
      // sibling after partitioning. The unchanged cfg alias covers the old
      // configuration; each part keeps precisely its authoritative PDC IDs.
      for(const key of ['evseId','officialEvseId','sourceEvseId','pdcId']){
        if(allPdc.has(text(out[key]))&&!local.has(text(out[key])))delete out[key];
      }
      return out;
    });
  }

  // A national row can hold several plugs, and a source can publish a price for each one.
  // Separate the plugs when their own prices differ; otherwise the row stays whole.
  function partitionPricedPdcGroups(evses,offerScopes){
    if(!(evses||[]).some(evse=>evse.pdcIds?.length>1))return evses||[];
    const scoped=offerScopes.filter(scope=>scope.evseIds.length);
    if(scoped.length<2)return evses;
    const priceKeys=new Map();
    const priceKey=scope=>{
      if(!priceKeys.has(scope))priceKeys.set(scope,[offerPriceCategory({...scope.offer,offerId:scope.id}),JSON.stringify([scope.offer.currency,scope.offer.pricing,scope.offer.metadata?.incompletePricingReason||null])]);
      return priceKeys.get(scope);
    };
    return evses.flatMap(evse=>{
      const ids=(evse.pdcIds||[]).map(text).filter(Boolean),originalId=text(evse.id||evse.evseId);
      if(ids.length<2||new Set(ids).size!==ids.length||num(evse.stalls)!==ids.length||!originalId)return[evse];
      const prices=new Map(ids.map(id=>[id,new Map()])),lanes=new Map();
      for(const scope of scoped)for(const raw of scope.evseIds){
        const id=raw.startsWith('irve-pdc:')?raw.slice(9):raw,own=prices.get(id);
        if(!own)continue;
        const [lane,price]=priceKey(scope);
        if(!own.has(lane))own.set(lane,new Map());
        const read=readingDay(scope.offer);
        if(!(own.get(lane).get(price)>read))own.get(lane).set(price,read);
        if(!lanes.has(lane))lanes.set(lane,new Set());lanes.get(lane).add(price);
      }
      const split=[...lanes].filter(([,values])=>values.size>1).map(([lane])=>lane);
      if(!split.length)return[evse];
      const groups=new Map();
      for(const id of ids){
        const key=JSON.stringify(split.map(lane=>[...(prices.get(id).get(lane)||[])].sort((a,b)=>a[1]===b[1]?a[0]<b[0]?-1:1:a[1]<b[1]?-1:1).map(([price])=>price)));
        groups.set(key,[...(groups.get(key)||[]),id]);
      }
      return groups.size<2?[evse]:pdcParts(evse,ids,[...groups.values()],originalId,':pdc:');
    });
  }
  // Day of the reading an offer comes from, when the source gives it.
  const readingDay=offer=>{
    const meta=offer?.metadata||{};
    return [...(meta.fetchedAts||[]),meta.fetchedAt,meta.observedAt].map(value=>text(value).slice(0,10)).filter(day=>/^\d{4}-\d\d-\d\d$/u.test(day)).sort().pop()||'';
  };
  // One roaming source can hold several prices for one plug: one per socket (domestic, Type 2,
  // CCS, CHAdeMO), or an older reading beside a newer one. Keep what applies to this socket:
  // its type, then the published power closest to the registered one, then the latest reading.
  const socketType=value=>{
    const label=text(value).toUpperCase();
    return /CHADEMO/u.test(label)?'CHADEMO':/CCS|COMBO/u.test(label)?'CCS':/\bEF\b|DOMESTIC|SCHUKO/u.test(label)?'EF':/TYPE 3|_T3/u.test(label)?'T3':/TYPE 2|_T2/u.test(label)?'T2':null;
  };
  const evseSocketLabel=evse=>text(evse?.label).replace(/^.*·\s*/u,'').replace(/\s*\d+(?:[.,]\d+)?\s*kW.*$/iu,'').trim();
  function otherSocketOffers(scopes,evse,connector,kind,power){
    const lanes=new Map(),dropped=[];
    for(const scope of scopes){
      if(!scope.evseIds.length)continue;
      const lane=offerPriceCategory({...scope.offer,offerId:scope.id});
      if(lane==='electroverse')lanes.set(lane,[...(lanes.get(lane)||[]),scope]);
    }
    const price=scope=>JSON.stringify([scope.offer.currency,scope.offer.pricing]);
    const several=rows=>rows.length>1&&new Set(rows.map(price)).size>1;
    for(const list of lanes.values()){
      if(!several(list))continue;
      const types=scope=>(scope.offer.metadata?.standards||[]).map(socketType).filter(Boolean);
      const type=socketType(connector.plugName||connector.type||connector.plugType)||socketType(evseSocketLabel(evse));
      const direct=value=>value==='CCS'||value==='CHADEMO';
      let kept=list.filter(scope=>!types(scope).length||(type?types(scope).includes(type):types(scope).every(value=>direct(value)===(kind==='DC'))));
      // A registered type the source does not name: at least never mix an AC price with a DC one.
      if(!kept.length&&type)kept=list.filter(scope=>types(scope).every(value=>direct(value)===(kind==='DC')));
      if(several(kept)){
        const gap=scope=>Math.abs(num(scope.offer.metadata.powerKw)-power),known=kept.filter(scope=>num(scope.offer.metadata?.powerKw)>0);
        const least=known.length?Math.min(...known.map(gap)):Infinity;
        if(least<=power*.1)kept=kept.filter(scope=>!known.includes(scope)||gap(scope)<=least+1e-9);
      }
      if(several(kept)){
        const days=new Map();
        for(const scope of kept){const key=price(scope),day=readingDay(scope.offer);if(!(days.get(key)>day))days.set(key,day);}
        const latest=[...days.values()].sort().pop();
        if(![...days.values()].includes(''))kept=kept.filter(scope=>days.get(price(scope))===latest);
      }
      dropped.push(...list.filter(scope=>!kept.includes(scope)));
      // A domestic socket never delivers the power registered for the whole plug.
      const powers=type==='EF'?kept.map(scope=>num(scope.offer.metadata?.powerKw)).filter(value=>value>0&&value<power):[];
      if(powers.length&&powers.length===kept.length)dropped.socketPowerKw=Math.max(...powers);
    }
    return dropped;
  }

  function guardElectraDirectPdcCoverage(offers,evses){
    if(!(offers||[]).some(isElectraDirectScopedOffer))return offers;
    const ids=(evses||[]).flatMap(e=>(e.pdcIds?.length?e.pdcIds:[e.evseId||e.officialEvseId||e.id])).map(text).filter(Boolean);
    return (offers||[]).map(o=>{
      if(o.kind!=='direct'||o.provider!=='Electra'||!text(o.id).startsWith('electra-direct-exact:')||o.sourceId!=='france-electra-direct-exact')return o;
      const scope=new Set((o.evseIds||[]).map(text));
      if(ids.length&&ids.every(id=>scope.has(id)||scope.has('irve-pdc:'+id)))return o;
      return {...o,metadata:{...o.metadata,incompletePricingReason:o.metadata?.incompletePricingReason||'electra_direct_group_scope_unverified'}};
    });
  }

  // Only for the independently requalified Electra DIRECT source. The raw
  // grid proves energy, but its congestion duration bands conflict with the
  // documented CPO policy. Never turn missing fee semantics into a zero total.
  function guardElectraDirectCongestion(offers,session={},include=true,input=session){
    const target=num(session.targetSoc),arrival=num(session.arrivalSoc),post=num(session.postChargeMinutes);
    // The existing planner derives zero dwell when no unplug time is supplied,
    // but its number helper can turn an explicitly unknown input SOC into 0.
    // Prove the original user input as well as the actual planned interval.
    const inputStart=num(input.startSoc??input.arrivalSoc),inputTarget=num(input.targetSoc);
    const explicitUnknownDwell=Object.hasOwn(input,'postChargeMinutes')&&num(input.postChargeMinutes)==null;
    const safe=!explicitUnknownDwell&&inputStart!=null&&inputTarget!=null&&inputStart>=0&&inputStart<=100&&inputTarget>=0&&inputTarget<=100&&
      target!=null&&arrival!=null&&post===0&&arrival>=0&&arrival<=target&&target<=80;
    return (offers||[]).map(offer=>{
      if(!isElectraDirectScopedOffer(offer))return offer;
      if(safe||include===false)return offer;
      return {...offer,metadata:{...offer.metadata,incompletePricingReason:
        offer.metadata.incompletePricingReason||'electra_direct_congestion_unverified'}};
    });
  }

  // Never rank a contradictory tariff as though it were a verified best price.
  // Keep its evidence in the alternatives so its own lane still says ambiguous.
  function consistentLaneEvaluation(evaluation,station,selectedSubscriptions=[]){
    if(!evaluation)return evaluation;
    const all=[evaluation.best,...(evaluation.alternatives||[])].filter(Boolean);
    const lanes=['direct',...(selectedSubscriptions||[]).map(id=>'subscription:'+text(id)),'electra','electroverse'];
    const grouped=evaluationLanes(evaluation);
    const valid=lanes.filter(lane=>grouped.get(lane)?.some(pricedItem))
      .map(lane=>tariffLaneState(evaluation,station,lane,grouped.get(lane)))
      .filter(state=>state.status==='priced'&&state.item).map(state=>state.item)
      .sort((a,b)=>Number(a.total)-Number(b.total));
    const best=valid[0]||null;
    return{...evaluation,best,alternatives:all.filter(item=>item!==best)};
  }
  // A platform location is independent evidence for a common physical site.
  // Compute once before offer filtering, without merging tariff scopes.
  // Numbered PUN sites with exact evidence can share one display card.
  // Never merge by street centroid, brand, or approximate proximity.
  function italianNumberedSiteKey(station){
    const norm=value=>text(value).normalize('NFKC').toLowerCase().replace(/\s+/gu,' ').trim();
    if(station.countryCode!=='IT'||!station.id||
      !station.provenance?.some(p=>p.sourceId==='italy-pun'&&p.sourceStationId))return null;
    const operator=norm(station.physicalOperator?.name),name=norm(station.name),address=norm(station.address);
    const civic=address.split(',').slice(0,-1).join(',').match(/(?:^|\s|,)\d+[a-z]?(?:\s*[-/]\s*[a-z0-9]+)?(?=\s*(?:$|[-,]))/u);
    if(operator!=='enel x way italia srl'||!name||!civic||
      !Number.isFinite(station.latitude)||!Number.isFinite(station.longitude)||
      !station.latitude||!station.longitude)return null;
    const access=station.access||{};
    return JSON.stringify(['IT','pun-numbered',name,address,operator,station.latitude,station.longitude,
      access.siteAccess||null,access.kind||null,access.days||access.hours||access.schedule||null]);
  }
  // Only sites corroborated independently. Keep the individual variants and
  // their access, EVSE identity and commercial offers intact.
  const verifiedSharedSiteRules=[
    // Powy confirms one hotel site with two AC and two DC points: https://powy.energy/es/historias-de-exito/abba-hotels/
    {key:'es-bilbao-abba-euskalduna',unpricedSummary:true,country:'ES',source:['spain-reve'],name:'Powy Spain Hotel ABBA Euskalduna, Bilbao',
      operator:'Powy',address:'Ventosa Bidea 34',lat:43.265143,lon:-2.948088,exactMemberPoints:true,
      memberPoints:Object.fromEntries(["156e235b-94c4-4781-8540-79a3201c6df8","fece9215-dc74-49e3-80b8-b51bd143d7e8"].map(id=>[id,["ES*PWY*EL0110*01*01","ES*PWY*EL0110*01*02","ES*PWY*EL0110*02*01","ES*PWY*EL0110*02*02"]])),
      pointProfiles:{"ES*PWY*EL0110*01*01":"AC|22","ES*PWY*EL0110*01*02":"AC|22","ES*PWY*EL0110*02*01":"DC|100","ES*PWY*EL0110*02*02":"DC|100"}},
    {key:'it-montaldo-piazza-superga',unpricedSummary:true,country:'IT',source:['italy-pun'],
      operator:'FlyElectric srl',address:'Piazza Superga, Montaldo Torinese',lat:45.0670567,lon:7.8505421,exactMemberPoints:true,
      connectorSpec:['AC',22],memberPoints:{"686bba1b57b1843a36ab400e":["56687*1"],"686bc43657b1843a36ab631c":["56687*2"]}},
    {key:'it-ewiva-ew-bo-00474',unpricedSummary:true,country:'IT',source:['italy-pun'],
      operator:'EWIVA SRL',address:'Interporto Palazzina Doganale, Bentivoglio',lat:44.61182,lon:11.375819,exactMemberPoints:true,
      connectorSpec:['DC',150],memberPoints:{"66a2419054cad20541f52add":["IT*EWI*EEW047402*1","IT*EWI*EEW047402*2"],"66a2432954cad20541f52d93":["IT*EWI*EEW047401*1","IT*EWI*EEW047401*2"]}},
    // Ewiva lists one parent EW_MB_00063 and confirms 3 installation units at this civic address.
    {key:'it-ewiva-ew-mb-00063',unpricedSummary:true,country:'IT',source:['italy-pun'],
      operator:'EWIVA SRL',address:'Via Galileo Galilei, 11, Caponago',lat:45.569398,lon:9.365862,exactMemberPoints:true,
      connectorSpec:['DC',300],memberPoints:{"65fc0235794bc404aea8a0ef":["IT*EWI*EEW006301*1","IT*EWI*EEW006301*2"],"65fc0238794bc404aea8a0f0":["IT*EWI*EEW006302*1","IT*EWI*EEW006302*2"],"65fc023b794bc404aea8a0f1":["IT*EWI*EEW006303*1","IT*EWI*EEW006303*2"]}},
    // Ewiva lists parent EW_RM_00927 at Via Ostiense 131: six CCS at 300 kW.
    // The operator's map pin differs from the national pin; never use proximity
    // or a street name as an alias. These are the six exact PUN identities.
    {key:'it-ewiva-ew-rm-00927',unpricedSummary:true,country:'IT',source:['italy-pun'],
      operator:'EWIVA SRL',address:'Ostiense, Roma',lat:41.866052,lon:12.480057,exactMemberPoints:true,
      connectorSpec:['DC',300],memberPoints:{"66a2437954cad20541f52e0b":["IT*EWI*EEW092701*1","IT*EWI*EEW092701*2"],"66a2437a54cad20541f52e0d":["IT*EWI*EEW092702*1","IT*EWI*EEW092702*2"],"66a2437b54cad20541f52e10":["IT*EWI*EEW092703*1","IT*EWI*EEW092703*2"]}},
    {key:'it-roma-via-gallia-2',country:'IT',source:['italy-pun'],
      operator:'ENEL X WAY ITALIA SRL',address:'Via Gallia, 2, Rome',exactMemberPoints:true,
      memberCoords:{'68035ebbbb24dd2c98ef511e':[41.881813,12.500259],'680360b0bb24dd2c98ef58e1':[41.881828,12.500274]},
      memberPoints:{'68035ebbbb24dd2c98ef511e':['IT*ENX*E20EP22T3KK1AL00294*1','IT*ENX*E20EP22T3KK1AL00294*2'],
        '680360b0bb24dd2c98ef58e1':['IT*ENX*E20EP22T3KK1AL00295*1','IT*ENX*E20EP22T3KK1AL00295*2']}},
    {key:'ch-morcote-garavello',country:'CH',source:['switzerland-national'],name:'AIL Morcote',operator:'AIL',
      address:'Strecia da la Filanda nan 6922 Morcote',lat:45.92475,lon:8.919802,
      memberPoints:Object.fromEntries('EC39XYWK EC6DS5K3 EC77QQ7N EC7B3AGN EC7H8JNL EC8QQKVB ECAFZNAX ECAZU6JY ECEBCWBM ECF2W2QU ECGRJV5D ECL84J5V ECLC2YTS ECPDFF8S ECRDQEBL ECREQ9JF ECUPB5DV ECYZ8GV7 ECZYVRVF'.split(' ').map(id=>['CH*AIL:CH*AIL*'+id,['CH*AIL*'+id]]))},
    {key:'nl-h20-own-parking',country:'NL',source:['netherlands-dotnl-national'],name:'H20 Esports Campus',operator:'E-Flux by Road',
      address:'Spinnekop 2, 1444GN, Purmerend',lat:52.518916,lon:4.97285,parkingType:'PARKING_LOT',twoAc:true,
      memberPoints:Object.fromEntries('656a097491cd4d001cdc72ac 656a0a15a9ff04001c2702b0 656a0a8aa9ff04001c270cac 656a0aee1df729001c5c3597 656a0b3afe084d001caff0c2'.split(' ').map(id=>['NL:EFL:'+id,null]))},
    {key:'nl-mennorode-hotel-parking',country:'NL',source:['netherlands-dotnl-national'],name:'Hotel Mennorode',operator:'E-Flux by Road',
      address:'Apeldoornseweg 185, 8075RJ, Elspeet',lat:52.278978,lon:5.805931,parkingType:'PARKING_LOT',exactLocalProfiles:true,
      memberPoints:{'NL:EFL:62ce9bdb4fbf25847c00e495':2,'NL:EFL:62ceba7779bdf00aa52da7db':2,
        'NL:EFL:62cebb0a6042710825cb109d':4,'NL:EFL:62cebb89c2028df8e32662c6':6}},
    {key:'fr-carrefour-market-coupvray',country:'FR',source:['france-national','prepared:france-national','prepared:FR:irve_static','prepared:FR:irve_national'],
      operator:'DRIVECO',address:"Rue d'Esbly, 77700 Coupvray, 77132",lat:48.89661,lon:2.80098,
      memberPoints:{FRDRVPALWZ50038129568661:['FRDRVEDHTX1','FRDRVEDHTX2','FRDRVEEMST1','FRDRVEEMST2'],
        FRDRVPALWZ50045365458646:['FRDRVECRVX1','FRDRVECRVX2','FRDRVEEGPQ1','FRDRVEFHMZ1']}}
  ];
  function verifiedSharedSiteKey(station,{forUnpricedSummary=false}={}){
    const rules=verifiedSharedSiteRules.filter(rule=>(!forUnpricedSummary||rule.unpricedSummary===true)&&station.countryCode===rule.country&&(rule.memberCoords||(station.latitude===rule.lat&&station.longitude===rule.lon)));
    if(!rules.length||!station.id)return null;
    const access=station.access||{},evses=station.evses||[];
    for(const rule of rules){
      if(accessRef(station.address)!==accessRef(rule.address)||
        accessRef(station.physicalOperator?.name)!==accessRef(rule.operator)||
        (rule.name&&accessRef(station.name)!==accessRef(rule.name))||
        (rule.parkingType&&access.parkingType!==rule.parkingType))continue;
      const provenIds=new Set((station.provenance||[]).filter(p=>rule.source.includes(p.sourceId)&&p.sourceStationId).map(p=>p.sourceStationId));
      if(provenIds.size!==1)continue;
      const id=[...provenIds][0];
      if(!Object.prototype.hasOwnProperty.call(rule.memberPoints,id))continue;
      const coords=rule.memberCoords?.[id];
      if(rule.memberCoords&&(!coords||coords[0]!==station.latitude||coords[1]!==station.longitude))continue;
      const expected=rule.memberPoints[id],actual=new Set(evses.flatMap(evse=>evse.pdcIds?.length?evse.pdcIds:[evse.officialEvseId||evse.sourceEvseId||evse.id]).filter(Boolean).map(accessRef));
      if(rule.exactLocalProfiles){
        if(access.kind!=='unknown'||access.siteAccess||access.limited!==false||
          (access.parkingRestrictions||[]).length||access.days||access.hours||access.schedule||evses.length!==expected||actual.size!==expected)continue;
        const exact=new Map(Array.from({length:expected},(_,i)=>[
          i<2?'dotnl-'+i+'-ac-9_7':'dotnl-'+i+'-ac-11_0',i<2?9.7:11]));
        if(evses.some(evse=>evse.connectors?.length!==1||connectorKind(evse.connectors[0])!=='AC'||
          num(evse.connectors[0].powerKw)!==exact.get(text(evse.id))))continue;
      }
      if(!rule.exactLocalProfiles&&expected&&(!actual.size||[...actual].some(point=>!expected.some(verified=>accessRef(verified)===point))))continue;
      if(rule.exactMemberPoints&&actual.size!==expected.length)continue;
      if(rule.pointProfiles&&evses.some(evse=>{
        const ids=evse.pdcIds?.length?evse.pdcIds:[evse.officialEvseId||evse.sourceEvseId||evse.id];
        const connectors=evse.connectors||[];
        return ids.length!==1||connectors.length!==1||
          rule.pointProfiles[ids[0]]!==connectorKind(connectors[0])+'|'+num(connectors[0].powerKw);
      }))continue;
      if(rule.connectorSpec&&(evses.length!==expected.length||evses.some(evse=>evse.connectors?.length!==1||
        connectorKind(evse.connectors[0])!==rule.connectorSpec[0]||num(evse.connectors[0].powerKw)!==rule.connectorSpec[1])))continue;
      if(rule.twoAc&&(evses.length!==2||actual.size!==2||evses.some(evse=>evse.connectors?.length!==1||
        connectorKind(evse.connectors[0])!=='AC'||![22,22.1].includes(num(evse.connectors[0].powerKw)))))continue;
      // Do not share a card when access differs even if location matches.
      return (rule.twoAc||rule.exactLocalProfiles?'NL|reviewed-local-pdc:':'')+JSON.stringify([rule.country,'verified-site',rule.key,access.siteAccess||null,access.kind||null,
        access.parkingType||null,access.parkingRestrictions||null,access.days||access.hours||access.schedule||null]);
    }
    return null;
  }
  // Exact successive ChargePlace Scotland records for the same four EVSEs.
  // Share the display only; prices and status stay on the original variants.
  function robRoyDisplayKey(station){
    const id=text(station.id||station.canonicalId);
    if(station.countryCode!=='GB'||!['GB:ocpi:CPS:12343692','GB:ocpi:CPS:5326581'].includes(id)||
      accessRef(station.name)!=='ROBROYSPORTSCENTRE'||
      accessRef(station.address)!=='ROBROYSPORTSCENTREGLASGOWG664BE'||
      accessRef(station.physicalOperator?.name)!=='CHARGEPLACESCOTLAND'||
      station.latitude!==55.933678||station.longitude!==-4.163337)return null;
    const access=station.access||{};
    if(access.kind!=='unknown'||access.siteAccess||access.parkingType||
      (access.parkingRestrictions||[]).length||access.schedule||access.hours||access.days)return null;
    const points=new Set(['GBCPSEFC181191','GBCPSEFC181192','GBCPSEFC181221','GBCPSEFC181222']);
    for(const evse of station.evses||[]){
      const ids=evse.pdcIds?.length?evse.pdcIds:[evse.officialEvseId||evse.id];
      const connectors=evse.connectors||[];
      if(ids.length!==1||!points.delete(accessRef(ids[0]))||connectors.length!==1||
        connectorKind(connectors[0])!=='AC'||num(connectors[0].powerKw)!==7)return null;
    }
    return points.size?null:'GB|verified-site:rob-roy-sports-centre';
  }
  function sharedLocationKey(station){
    const robRoy=robRoyDisplayKey(station);if(robRoy)return robRoy;
    const verified=verifiedSharedSiteKey(station);if(verified)return verified;
    if(station.countryCode==='IT')return italianNumberedSiteKey(station);
    if(station.countryCode!=='FR'||!station.id||!station.provenance?.some(p=>p.sourceId==='france-national'&&p.sourceStationId))return null;
    const ids=new Set((station.offers||[]).filter(offer=>offer.metadata?.verified===true&&
      offer.metadata?.identityMode==='exact_national_irve_evse'&&offer.evseIds?.length)
      .map(offer=>text(offer.metadata.electraLocationId)).filter(Boolean));
    const facts=[station.name,station.address,station.physicalOperator?.name].map(accessRef);
    if(ids.size!==1||!facts.every(Boolean)||!Number.isFinite(station.latitude)||!Number.isFinite(station.longitude))return null;
    return ['FR','location',...ids,...facts,station.latitude,station.longitude].join('|');
  }
  function variantsByPower(w,rows,session,selectedSubscriptions=[],diagnosticOptions={}){
    const planner=w.TCCV9SessionPlannerEngine,sessionEngine=w.TCCV9SessionEngine,scoreEngine=w.TCCV9StationScoreEngine;
    if(!planner?.planStation||!sessionEngine?.evaluateStation||!sessionEngine?.offerMatchesChargingKind||!scoreEngine?.scoreStation)throw new Error('per-power pricing engines unavailable');
    const variants=[];
    for(const row of rows||[]){
      const station={...row.station,...(row.station?.offers?{offers:row.station.offers.map(everyPlugOffer)}:{}),evses:partitionElectraDirectPdcGroups({...row.station,evses:realEvses(row.station)}),sharedSiteKey:franceProof.keyFor(row.station,diagnosticOptions.franceIndex)||sharedLocationKey(row.station||{})},groups=new Map(),unknownEvses=new Map(),unknownConnectorIds=new Set();
      const offerScopes=(station.offers||[]).map(preparedOfferScope);
      station.evses=partitionPricedPdcGroups(station.evses,offerScopes);
      for(const [evseIndex,evse] of (station.evses||[]).entries()){
        const evseKey=text(evse.id||evse.evseId)||'evse-'+evseIndex;
        const evseTokens=new Set([evseKey,text(evse.evseId),...(evse.aliases||[]).map(text),...(evse.pdcIds||[]).map(text)].filter(Boolean));
        const evseScope=[...evseTokens];
        if(!(evse.connectors||[]).length)unknownEvses.set(evseIndex,[]);
        for(const [connectorIndex,raw] of (evse.connectors||[]).entries()){
        let power=num(raw.powerKw??raw.power??evse.powerKw);
        if(power==null||power<=0){
          const previous=unknownEvses.get(evseIndex)||[];previous.push(raw);unknownEvses.set(evseIndex,previous);
          if(raw.id||raw.connectorId)unknownConnectorIds.add(text(raw.id||raw.connectorId));
          continue;
        }
        const connector={...raw,powerKw:power},kind=connectorKind(connector),connectorId=text(connector.id||connector.connectorId)||null,plug=text(connector.plugName||connector.type||connector.plugType)||null;
        const connectorTokens=new Set(connectorId?[connectorId]:[]);
        const applicable=offerScopes.filter(scope=>scopeMatches(scope,evseTokens,connectorTokens)&&
          sessionEngine.offerMatchesChargingKind(scope.offer,kind,power,plug,connectorId,evseScope));
        const others=otherSocketOffers(applicable,evse,connector,kind,power);
        if(others.socketPowerKw)power=connector.powerKw=others.socketPowerKw;
        const matching=applicable.filter(scope=>!others.includes(scope)).map(scope=>scope.id).sort();
        const key=[kind,floorPower(power),matching.join(',')].join('|');
        const group=groups.get(key)||{kind,powerKw:floorPower(power),offerIds:matching,evseConnectors:new Map(),evseKeys:new Set(),evseTokens:new Set(),connectorIds:new Set(),otherSockets:new Set()};
        others.forEach(scope=>group.otherSockets.add(scope));
        const connectors=group.evseConnectors.get(evseIndex)||[];
        connectors.push({connectorIndex,connector});group.evseConnectors.set(evseIndex,connectors);group.evseKeys.add(evseKey);
        evseTokens.forEach(id=>group.evseTokens.add(id));connectorTokens.forEach(id=>group.connectorIds.add(id));groups.set(key,group);
        }
      }
      for(const group of groups.values()){
        const evses=[];
        for(const [evseIndex,connectors] of group.evseConnectors){
          const original=station.evses[evseIndex];
          evses.push({...original,connectors:connectors.map(item=>item.connector)});
        }
        const scopedOffers=offerScopes.filter(scope=>!group.otherSockets.has(scope)&&scopeMatches(scope,group.evseTokens,group.connectorIds)).map(scope=>scope.offer);
        const guardedOffers=guardElectraDirectPdcCoverage(guardUnverifiedPowerOffers(station,group.kind,group.powerKw,scopedOffers),evses);
        const unparsedOffers=(station.unparsedOffers||[]).filter(offer=>group.evseKeys.has(text(offer.scope?.evseId))&&
          (offer.scope?.connectorId==null||group.connectorIds.has(text(offer.scope.connectorId))));
        const variant={...station,evses,offers:guardedOffers.concat(electraPlusOffers({...station,offers:guardedOffers},selectedSubscriptions)),unparsedOffers},routeMap={[text(station.id||station.canonicalId||station.stationId)]:row.route||{}};
        const plan=planner.planStation(variant,session,{route:{byStationId:routeMap}});
        variant.offers=guardElectraDirectCongestion(variant.offers,plan.effectiveSession,diagnosticOptions.electraDirectIncludeCongestion!==false,session);
        const evaluate=used=>sessionEngine.evaluateStation(variant,used,{...diagnosticOptions,selectedSubscriptions,targetCurrency:session.targetCurrency||'EUR',fxRates:session.fxRates||{}});
        let rawEvaluation=evaluate(plan.effectiveSession);
        if(unverifiedAcPower(group.kind,group.powerKw)){
          // Alternating or direct current: only a price that is the same for both is certain.
          const totals=result=>new Map([result.best,...(result.alternatives||[])].filter(Boolean).map(item=>[item.offerId,num(item.total)]));
          const other=planner.planStation({...variant,evses:evses.map(evse=>({...evse,connectors:evse.connectors.map(c=>({...c,kind:'DC'}))}))},session,{route:{byStationId:routeMap}});
          const slow=totals(rawEvaluation),fast=totals(evaluate(other.effectiveSession)),unsure=new Set([...slow.keys()].filter(id=>slow.get(id)!==fast.get(id)));
          if(unsure.size){
            variant.offers=variant.offers.map(offer=>unsure.has(text(offer.id||offer.offerId))?{...offer,metadata:{...offer.metadata,incompletePricingReason:'ac_power_unverified'}}:offer);
            rawEvaluation=evaluate(plan.effectiveSession);
          }
        }
        const evaluation=consistentLaneEvaluation(rawEvaluation,variant,selectedSubscriptions);
        const score=scoreEngine.scoreStation(variant,evaluation,plan.effectiveSession,{route:{byStationId:routeMap},plan});
        const line={kind:group.kind,powerKw:group.powerKw,count:group.evseKeys.size};
        variants.push({...row,station:variant,powerLine:line,plan,evaluation,score,total:num(pricedBest(evaluation)?.total),costPerKm:num(pricedBest(evaluation)?.costPerRecoveredKm),recoveredKm:num(evaluation?.recoveredKm),displayKey:[text(station.name),line.kind,line.powerKw,group.offerIds.join(',')].join('|')});
      }
      if(!groups.size&&!unknownEvses.size){
        variants.push({...row,powerLine:{kind:'UNKNOWN',powerKw:null,count:0},evaluation:null,total:null,costPerKm:null});
      }
      if(unknownEvses.size){
        const evses=[...unknownEvses].map(([index,connectors])=>({...station.evses[index],connectors}));
        const evseIds=new Set(evses.map(evse=>text(evse.id||evse.evseId)));
        const unparsedOffers=(station.unparsedOffers||[]).filter(offer=>evseIds.has(text(offer.scope?.evseId))&&
          (offer.scope?.connectorId==null||unknownConnectorIds.has(text(offer.scope.connectorId))));
        variants.push({...row,station:{...station,evses,offers:[],unparsedOffers},
          powerLine:{kind:'UNKNOWN',powerKw:null,count:evseIds.size},evaluation:null,total:null,costPerKm:null,
          displayKey:[text(station.name),'UNKNOWN'].join('|')});
      }
    }
    return variants;
  }

  function siteKey(st,power){
    const normalize=value=>text(value).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,' ').trim();
    const latitude=num(st?.latitude),longitude=num(st?.longitude);
    const place=isTeslaStation(st)&&latitude!=null&&longitude!=null
      ?'tesla-site|'+latitude.toFixed(3)+'|'+longitude.toFixed(3)
      :(normalize(st?.address)||normalize(st?.name))+'|'+latitude?.toFixed(3)+'|'+longitude?.toFixed(3);
    return [text(st?.countryCode),normalize(st?.physicalOperator?.name),place,power].join('|');
  }
  function powerBuckets(st){
    const buckets=new Map();
    for(const evse of st?.evses||[]){
      const pdcs=(evse?.pdcIds||[]).map(text).filter(Boolean);
      const identity=text(evse?.aliases?.[0]||evse?.id);
      const count=Math.max(1,Math.floor(num(evse?.stalls)||1));
      const ids=pdcs.length?pdcs:Array.from({length:count},(_,index)=>`${identity}:${index}`);
      for(const connector of evse?.connectors||[]){
        const power=floorPower(connector?.powerKw);
        if(power==null||power<=0)continue;
        if(!buckets.has(power))buckets.set(power,new Set());
        for(const id of ids)buckets.get(power).add(id);
      }
    }
    if(!buckets.size)buckets.set(0,new Set());
    return buckets;
  }
  function energyOnlyEvaluation(row,power){
    const evaluations=[row.evaluation?.best,...(row.evaluation?.alternatives||[])].filter(Boolean);
    const connectors=(row.station?.evses||[]).flatMap(evse=>evse.connectors||[]).filter(connector=>floorPower(connector.powerKw)===power);
    for(const evaluated of evaluations){
      if(!pricedItem(evaluated))continue;
      const offer=(row.station?.offers||[]).find(offer=>text(offer.id)===text(evaluated.offerId)&&offer.metadata?.energyOnly===true);
      if(!offer)continue;
      const kinds=(offer.connectorKinds||[]).map(kind=>text(kind).toUpperCase());
      const eligible=connectors.some(connector=>{
        const kind=text(connector.kind).toUpperCase(),value=num(connector.powerKw);
        return (!kinds.length||kinds.includes(kind))&&(num(offer.minPowerKw)==null||floorPower(value)>=floorPower(offer.minPowerKw))&&(num(offer.maxPowerKw)==null||floorPower(value)<=floorPower(offer.maxPowerKw));
      });
      if(eligible)return{...row.evaluation,best:evaluated,alternatives:[],incomplete:[]};
    }
    return null;
  }
  function stationAtPower(station,power){
    const evses=(station?.evses||[]).map(evse=>({...evse,connectors:(evse.connectors||[]).filter(connector=>floorPower(connector.powerKw)===power)})).filter(evse=>evse.connectors.length);
    return {...station,evses};
  }
  function evaluatePower(row,power,context){
    const station=stationAtPower(row.station,power),engine=context.engine,area=context.area;
    const session=area?.effectiveSession,route=area?.routes;
    if(!station.evses.length||!session||!engine?.planStation||!engine?.evaluateStation)return null;
    const plan=engine.planStation(station,session,{route});
    const evaluation=engine.evaluateStation(station,plan.effectiveSession||session,{
      selectedSubscriptions:context.selectedSubscriptions||[],targetCurrency:session.targetCurrency||'EUR',fxRates:session.fxRates||{}
    });
    const score=engine.scoreStation?.(station,evaluation,plan.effectiveSession||session,{route,plan})||row.score;
    return{...row,station,plan,evaluation,score,total:num(pricedBest(evaluation)?.total),costPerKm:num(pricedBest(evaluation)?.costPerRecoveredKm),distanceKm:num(score?.distanceKm??row.distanceKm)};
  }
  function combinedEvaluation(group){
    const selected=group.evaluation;
    const all=group.evaluations.flatMap(evaluation=>[evaluation?.best,...(evaluation?.alternatives||[]),...(evaluation?.incomplete||[])]).filter(Boolean);
    const unique=new Map();
    for(const offer of all){
      const key=[text(offer.provider),text(offer.kind),text(offer.subscriptionId),Number.isFinite(offer.total)?Number(offer.total).toFixed(6):text(offer.result?.reason)].join('|');
      if(!unique.has(key))unique.set(key,offer);
    }
    const values=[...unique.values()];
    const best=pricedBest(selected);
    const bestKey=best&&[text(best.provider),text(best.kind),text(best.subscriptionId),Number.isFinite(best.total)?Number(best.total).toFixed(6):text(best.result?.reason)].join('|');
    return{...(selected||{}),best,alternatives:values.filter(offer=>pricedItem(offer)&&[text(offer.provider),text(offer.kind),text(offer.subscriptionId),Number.isFinite(offer.total)?Number(offer.total).toFixed(6):text(offer.result?.reason)].join('|')!==bestKey),incomplete:values.filter(offer=>!pricedItem(offer))};
  }

  function tariffGroupSignature(row){
    if(isTeslaStation(row?.station))return'tesla-identity';
    const evaluation=row?.evaluation;
    if(!evaluation)return'non-disponible';
    const entries=[evaluation.best,...(evaluation.alternatives||[]),...(evaluation.incomplete||[])].filter(Boolean);
    if(!entries.length)return'non-disponible';
    return entries.map(item=>{
      const source=(row.station?.offers||[]).find(offer=>text(offer?.id||offer?.offerId)===text(item.offerId));
      return JSON.stringify([offerPriceCategory(item),text(item.provider),text(item.subscriptionId),num(item.total),
        item.comparable===false?text(item.result?.reason||item.incompletePricingReason):'',
        source?.pricing||item.result?.matchedRule||null]);
    }).sort().join('||');
  }
  function groupRows(rows,context){
    const groups=new Map();
    for(const row of rows||[]){
      for(const [power,ids] of powerBuckets(row.station)){
        const key=siteKey(row.station,power)+'|'+connectorKind((row.station?.evses||[]).flatMap(evse=>evse.connectors||[]).find(connector=>floorPower(connector.powerKw)===power)||{})+'|'+tariffGroupSignature(row),selectedConnector=text(row.evaluation?.chargingConnectorId);
        const matchingConnector=selectedConnector&&(row.station?.evses||[]).some(evse=>(evse.connectors||[]).some(connector=>text(connector.id)===selectedConnector&&floorPower(connector.powerKw)===power));
        const scoped=context?evaluatePower(row,power,context):null;
        const evaluated=matchingConnector||(!selectedConnector&&power===floorPower(maxPower(row.station)));
        const evaluation=scoped?.evaluation||(evaluated?row.evaluation:energyOnlyEvaluation(row,power));
        const candidate={...(scoped||row),displayPowerKw:power,evaluation,total:num(pricedBest(evaluation)?.total),costPerKm:num(pricedBest(evaluation)?.costPerRecoveredKm)};
        let group=groups.get(key);
        if(!group){group={...candidate,pointIds:new Set(),pointCount:0,groupedStationCount:0,evaluations:[]};groups.set(key,group);}
        if(evaluation)group.evaluations.push(evaluation);
        group.groupedStationCount++;
        if(isTeslaStation(row.station))group.pointCount=Math.max(group.pointCount,ids.size||1);
        else if(ids.size){for(const id of ids)group.pointIds.add(id);}else group.pointCount++;
        if((Number.isFinite(candidate.total)&&(!Number.isFinite(group.total)||candidate.total<group.total))||(!Number.isFinite(group.total)&&candidate.distanceKm<group.distanceKm))Object.assign(group,{station:candidate.station,evaluation:candidate.evaluation,score:candidate.score,route:candidate.route,total:candidate.total,distanceKm:candidate.distanceKm,distanceEstimated:candidate.distanceEstimated});
      }
    }
    return [...groups.values()].map(group=>{group.pointCount+=group.pointIds.size;delete group.pointIds;group.evaluation=combinedEvaluation(group);delete group.evaluations;return group;});
  }

  // A presentation card uses the canonical station identity. Pricing stays on
  // the already evaluated connector/offer variants, never on a merged station.
  function pdcEntries(row){
    const entries=new Map();
    for(const [index,evse] of (row?.station?.evses||[]).entries()){
      const evseId=text(evse?.id||evse?.evseId)||'EVSE '+(index+1);
      const exactIds=(evse?.pdcIds?.length?evse.pdcIds:(evse?.officialEvseId?[evse.officialEvseId]:[])).map(text).filter(Boolean);
      const count=exactIds.length||Math.max(1,Math.floor(num(evse?.stalls)||1));
      const ids=exactIds.length?exactIds:Array.from({length:count},(_,slot)=>evseId+':slot:'+slot);
      for(const [slot,id] of ids.entries()){
        const entry=entries.get(id)||{id,label:exactIds.length?id:'PDC '+(slot+1)+' · identifiant individuel non fourni',evses:[]};
        if(!entry.evses.includes(evse))entry.evses.push(evse);
        entries.set(id,entry);
      }
    }
    return [...entries.values()];
  }
  function cardLanes(subscriptions=[]){return['direct',...(subscriptions||[]).map(id=>'subscription:'+text(id)),'electra','electroverse'];}
  // Reviewed physical sites only. Match authoritative source records, plus
  // operator and address evidence. Never group a different branch by brand/city.
  // The key controls display and pagination, not source/admission or pricing.
  const reviewedPhysicalSites=[
    {key:'carrefour-fecamp-leborgne',label:'Carrefour Fécamp',operator:/^ALLEGO(?:FR[A-Z0-9]+)?$/u,
      operatorAddress:/RUECHARLESLEBORGNE/u,
      stations:new Set(['FRALLPEVCARSFCAMP','FREVCP000155']),
      points:/^(?:FRALLEGO|FREVCE)(900[0-9]{4})$/u},
    {key:'ibis-budget-fecamp',label:'ibis budget Fécamp',operator:/^GREENSPOT/u,
      operatorAddress:/^(?:BD|BOULEVARD)SUZANNECLEMENT/u,
      stations:new Set(['FR5GSE1000085939','FR5GSE1234595642','FRGSPP1234595642','FRGSPP12345956421','FRGSPP90171154']),
      points:/^(?:FR5GSE|FRGSPP|FRGSPE)(1000085939[123]|1234595642[12])$/u},
    {key:'leclerc-fecamp-2010',label:'E.Leclerc Fécamp',operator:/^ELECLERC/u,
      operatorAddress:/^2010ROUTEDUHAVRESAINTLEONARD76400/u,
      stations:new Set(['FRLE2P7044674520942461603','FRLE2P8723478188388482331'])},
    {key:'aldi-fecamp-suzanne-clement',label:'ALDI Fécamp',operator:/^ALDI(?:SARL|MARCHE[A-Z0-9]+)?$/u,
      operatorAddress:/^(?:BD|BOULEVARD)SUZANNECLEMENT(?:76400FECAMP|FECAMP76400)(?:FRANCE|76259)?$/u,
      stations:new Set(['FRALNP25011134'])},
    {key:'mcdonalds-fecamp',label:'McDonald’s Fécamp',operator:/^IZIVIA/u,
      operatorAddress:/^(?:BD|BOULEVARD)DELAREPUBLIQUE76400FECAMP/u,
      stations:new Set(['FRIZFPFAST97'])}
  ];
  function reviewedPhysicalSite(station){
    if(station?.countryCode!=='FR')return null;
    const sources=[station.sourceStationId,...(station.provenance||[]).filter(p=>/^(?:prepared:)?(?:france-national|FR:irve_static|FR:irve_national)$/u.test(p.sourceId)).map(p=>p.sourceStationId)].map(accessRef);
    const address=accessRef(station.address);
    const names=[station.physicalOperator?.id,station.physicalOperator?.name].map(accessRef);
    return reviewedPhysicalSites.find(rule=>
      sources.some(id=>rule.stations.has(id))&&names.some(name=>rule.operator.test(name))&&rule.operatorAddress.test(address))||null;
  }
  const venissieuxTech=new Map([
    ...['9005491','9005492','9005551','9005552'].map(id=>[id,'AC|22']),
    ...['9002501','9002503'].map(id=>[id,'DC|150']),
    ...['9002131','9002132','9002141','9002142'].map(id=>[id,'DC|300'])
  ]);
  const venissieuxSite={key:'carrefour-venissieux-136',label:'Carrefour Vénissieux'};
  function venissieuxRole(station){
    if(station?.countryCode!=='FR'||!station.id||
      ![station.physicalOperator?.id,station.physicalOperator?.name].map(accessRef).includes('ALLEGO'))return null;
    const sourceIds=new Set([station.sourceStationId,...(station.provenance||[]).filter(p=>
      /^(?:prepared:)?(?:france-national|FR:irve_static|FR:irve_national)$/u.test(p.sourceId)).map(p=>p.sourceStationId)]);
    const lat=num(station.latitude),lon=num(station.longitude),address=accessRef(station.address);
    if(sourceIds.has('FRALLPEVCARSVNISX')&&lat===45.71575&&lon===4.87724&&
      address==='CARREFOURVENISSIEUX136BOULEVARDJOLIOTCURIE69200VENISSIEUX69259')return 'old';
    if(sourceIds.has('FREVCP000165')&&lat===45.71582&&lon===4.8773&&
      address==='136BOULEVARDJOLIOTCURIEBP7569259')return 'current';
    return null;
  }
  function venissieuxPair(rows){
    const members={};
    for(const {station} of rows||[]){
      const role=venissieuxRole(station);if(!role)continue;
      if(members[role]&&members[role].id!==station.id)return null;
      members[role]=station;
    }
    if(!members.old||!members.current||members.old.id===members.current.id||
      siteAccess(members.old)!==siteAccess(members.current))return null;
    for(const [role,station] of Object.entries(members)){
      const expected=new Map(venissieuxTech), prefix=role==='old'?'FRALLEGO':'FREVCE';
      if(role==='current')expected.set('9002502','DC|50');
      const observed=new Set();
      for(const evse of station.evses||[]){
        if(!(evse.pdcIds||[]).length)return null;
        for(const point of evse.pdcIds||[]){
          const suffix=text(point).slice(prefix.length),tech=expected.get(suffix);
          if(!text(point).startsWith(prefix)||!tech||!(evse.connectors||[]).length||
             (evse.connectors||[]).some(c=>connectorKind(c).toUpperCase()+'|'+num(c.powerKw)!==tech))return null;
          observed.add(suffix);
        }
      }
      if(observed.size!==expected.size)return null;
    }
    return {old:members.old.id,current:members.current.id};
  }
  // One physical site is often split into one source record per charge point.
  // Same operator, same access, same postal address and same place: one card.
  // Proximity alone never groups; tariffs stay on each original record.
  const siteWords=value=>text(value).normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase().replace(/ß/gu,'ss')
    .replace(/strasse\b|str\b\.?/gu,'str').replace(/\b(?:avenue|avda?)\b/gu,'av').replace(/\b(?:boulevard|blvd)\b/gu,'bd').replace(/\bwy\b/gu,'way')
    .replace(/\b\d{5}\b/gu,' ').match(/\d+|\p{L}+/gu)||[];
  function siteFacts(station){
    const country=text(station.countryCode),whole=openingAt(station,{date:'2026-01-05',time:'12:00'})?.whole===true;
    // French operators declare hours post by post: limited hours alone do not make another place. The card shows them.
    const access=country==='FR'&&station.access?.kind==='weekly'&&!whole?{...station.access,kind:'unknown',days:null,hours:null,schedule:null}:station.access||{};
    // A British or Dutch postcode is not a street number.
    const address=country==='GB'?text(station.address).replace(/\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b/giu,' '):
      country==='NL'?text(station.address).replace(/\b\d{4}\s?[A-Z]{2}\b/giu,' '):text(station.address);
    const all=siteWords(address),numbers=all.filter(word=>/^\d/u.test(word)),name=siteWords(station.name),label=name.join(' ')+' '+all.join(' ');
    return{id:text(station.id),name,latitude:num(station.latitude),longitude:num(station.longitude),
      words:new Set(all.filter(word=>!/^\d/u.test(word)&&!/^(?:france|deutschland|germany|italia|italy|nederland|netherlands)$/u.test(word))),
      place:name.filter(word=>word.length>2&&!/^\d/u.test(word)&&!siteWords(station.physicalOperator?.name).includes(word)&&!/^(?:gmbh|sas|srl|spa|the|station|borne|bornes|parking)$/u.test(word)),
      street:siteWords(address.split(',')[0]).join(''),numbers:numbers.sort().join(' '),civic:numbers.some(word=>word.length<4),
      motorway:/\b(?:autobahn|bab|raststatte|rastplatz|rasthof|autostrada|autoroute|autopista|autovia|motorway|services|snelweg|verzorgingsplaats)\b|\baire d/u.test(label)||
        /\b(?:a|ap|m)\W?\d{1,3}\b/iu.test(address),
      side:[...new Set(label.match(/\b(?:nord|sud|est|ouest|ost|west|ovest|norte|sur|este|oeste|north|south|east|noord|zuid|oost|northbound|southbound|eastbound|westbound)\b/gu)||[])].sort().join(' '),
      code:siteAccess(station),
      access:[siteAccess(station),access.kind||'',access.parkingType||'',
        JSON.stringify([access.parkingRestrictions||null,access.days||access.hours||access.schedule||null])].join('|')};
  }
  function samePhysicalSite(a,b){
    const metres=Math.hypot((a.latitude-b.latitude)*111320,(a.longitude-b.longitude)*111320*Math.cos(a.latitude*Math.PI/180));
    if(metres>100)return false;
    // At one exact point, records that only word access differently are one stop.
    if(a.access!==b.access&&(metres>1||a.code!==b.code&&[a.code,b.code].some(code=>['pmr','check','industrial','restricted','reviewed'].includes(code))))return false;
    // The two sides of a motorway are two stops, even a few metres apart.
    if(a.side!==b.side&&(a.motorway||b.motorway||metres>30)||(a.motorway||b.motorway)&&metres>20)return false;
    if(metres<=1&&a.street.length>5&&a.street===b.street&&a.numbers===b.numbers)return true;
    if(metres<=1&&a.place.length&&b.place.length){
      // Same place name at one point, address written in two ways.
      const [few,many]=a.place.length<=b.place.length?[a.place,b.place]:[b.place,a.place];
      if(few.every(word=>many.includes(word))&&[...a.words].filter(word=>word.length>2&&b.words.has(word)).length>1)return true;
    }
    if(!a.words.size||!b.words.size)return metres<=1&&!a.words.size&&!b.words.size&&a.numbers===b.numbers&&a.name.length>0&&a.name.join(' ')===b.name.join(' ');
    const [small,large]=a.words.size<=b.words.size?[a.words,b.words]:[b.words,a.words];
    // "4 rue X, Paris" and "4 rue X" agree; another street or town does not.
    if(small.size!==large.size&&small.size<2||[...small].some(word=>!large.has(word)))return false;
    if(a.numbers===b.numbers&&(metres<=1||a.civic&&b.civic))return true;
    // Plots of one street registered at one exact point.
    if(a.numbers!==b.numbers)return metres<=1&&small.size===large.size&&[a,b].every(x=>!/\d{5}/u.test(x.numbers));
    // No street number: adjacent posts only, unless their own names carry different numbers of that street.
    // Further away, only one name and one street address, word for word.
    if(metres>30)return small.size>2&&small.size===large.size&&a.name.length>1&&a.name.join(' ')===b.name.join(' ')&&a.street.length>5&&a.street===b.street;
    if(small.size<2)return false;
    const own=x=>x.name.length>1&&(/^\d/u.test(x.name[0])||x.name.some(word=>word.length>3&&x.words.has(word)))?x.name.filter(word=>/^\d/u.test(word)).join(' '):'';
    return own(a)===own(b);
  }
  // Public name of a grouped card when each record names its own post.
  function sharedSiteName(stations){
    const names=[...new Set(stations.map(stationDisplayName))];
    if(names.length===1)return null;
    const split=names.map(name=>name.split(/\s+/u));let shared=split[0];
    for(const words of split){let i=0;while(i<shared.length&&i<words.length&&shared[i]===words[i])i++;shared=shared.slice(0,i);}
    const generic=/^(?:via|viale|strada|piazza|corso|rue|avenue|calle|carrer|auf|und|and|the|des|les|del|della|station|borne|bornes|rangee|zone|laadpaal|paal|wallbox|connector|parking|parkplatz)$/u;
    while(shared.length&&(!/\p{L}{3}/u.test(shared.at(-1))||siteWords(shared.at(-1)).every(word=>word.length<3||generic.test(word))))shared=shared.slice(0,-1);
    const prefix=shared.join(' ').replace(/[\s\-–(/|:,]+$/u,''),known=new Set(siteWords(stations[0].physicalOperator?.name));
    const place=siteWords(prefix).filter(word=>/^\p{L}{3,}$/u.test(word)&&!generic.test(word)&&!known.has(word));
    if(!prefix.includes(' · ')&&place.length&&(place.length>1||/\s/u.test(prefix)))return prefix;
    const complete=names.filter(name=>{const own=new Set(siteWords(name));return names.every(other=>siteWords(other).every(word=>own.has(word)));});
    if(complete.length)return complete[0];
    const operator=operatorDisplayName(stations[0].physicalOperator?.name),street=cleanStationLabel(stations[0].address).split(',')[0].trim();
    return operator&&street?operator+' · '+street:null;
  }
  // stations: every record of the search. baseKey: the key each already has.
  function physicalSiteGroups(stations,baseKey){
    const parent=new Map(),members=new Map(),cells=new Map(),sites=new Map(),bases=new Map(),twins=new Map();
    const root=id=>{while(parent.get(id)!==id){parent.set(id,parent.get(parent.get(id)));id=parent.get(id);}return id;};
    for(const station of stations||[]){
      const id=text(station?.id),key=text(baseKey?.(station)||id),latitude=num(station?.latitude),longitude=num(station?.longitude);
      const operator=text(station?.physicalOperator?.name).toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
      if(!id||!operator||latitude==null||longitude==null||!latitude&&!longitude||isTeslaStation(station)||
        parent.has(id)||key.startsWith('FR|site:')||key.startsWith('NL|reviewed-local-pdc:'))continue;
      const member={id,station,key,x:Math.floor(latitude/.001),y:Math.floor(longitude/.002),bucket:text(station.countryCode)+'|'+operator};
      parent.set(id,id);members.set(id,member);
      if(bases.has(key))parent.set(root(id),root(bases.get(key)));else bases.set(key,id);
      const twin=text(station.twinSiteKey);
      if(twin){if(twins.has(twin))parent.set(root(id),root(twins.get(twin)));else twins.set(twin,id);}
      const cell=member.bucket+'|'+member.x+'|'+member.y;
      if(!cells.has(cell))cells.set(cell,[]);cells.get(cell).push(member);
    }
    const facts=member=>member.facts||=siteFacts(member.station);
    for(const member of members.values())for(let dx=-1;dx<2;dx++)for(let dy=-1;dy<2;dy++)
      for(const other of cells.get(member.bucket+'|'+(member.x+dx)+'|'+(member.y+dy))||[])
        if(other.id<member.id&&root(other.id)!==root(member.id)&&samePhysicalSite(facts(member),facts(other)))parent.set(root(member.id),root(other.id));
    const grouped=new Map();
    for(const [id,member] of members){const r=root(id);if(!grouped.has(r))grouped.set(r,[]);grouped.get(r).push(member);}
    for(const group of grouped.values()){
      if(group.length<2||new Set(group.map(member=>member.key)).size<2)continue;
      const ids=group.map(member=>member.id).sort(),name=sharedSiteName(group.map(member=>member.station));
      const mixed=new Set(group.map(member=>siteAccess(member.station))).size>1;
      for(const id of ids)sites.set(id,{key:SITE_TAG+text(group[0].station.countryCode)+'|'+ids[0],name,mixed});
    }
    return sites;
  }
  const SITE_TAG='SITE|';
  // Operators change: the French register then keeps a charging point twice, under the former operator's code and the new one's.
  // The terminal number after the operator's prefix is the same. One plug is one point, with the prices published under either code.
  // Some numbers start with the town's code and are used again by another network of the same town: beyond 100 m, only the
  // successions known from the register count, whose former records are sometimes placed a few hundred metres off.
  const TWIN_METRES=100,SUCCESSION_METRES=2500,SUCCESSIONS=[/^(?:FRALLEGO|FREVCE)$/u,/^(?:FRGSPP?E?|FR5GSE)$/u,/^(?:FRLMSE|FRSRGE|FRZEEE)$/u];
  function terminalCode(id){
    // Allego and Greenspot also used prefixes of their own.
    const code=/^(FRALLEGO|FRGSPPE?(?=\d)|[A-Z]{2}[A-Z0-9]{3}E)([A-Z0-9]+)$/u.exec(id);
    return code&&code[2].replace(/\D/gu,'').length>=6?{owner:code[1],terminal:code[2]}:null;
  }
  // The stations of one search are its own copies: they are completed in place, and those left without a point are removed.
  function mergeTwinPoints(stations){
    const points=new Map();
    for(const station of stations||[]){
      if(station?.countryCode!=='FR'||isTeslaStation(station)||num(station.latitude)==null||num(station.longitude)==null)continue;
      for(const evse of station.evses||[])for(const raw of evse.pdcIds||[]){
        const id=text(raw),code=terminalCode(id);if(!code)continue;
        if(!points.has(code.terminal))points.set(code.terminal,[]);
        const list=points.get(code.terminal),known=list.find(p=>p.id===id&&p.station===station),power=Math.max(0,...(evse.connectors||[]).map(c=>num(c.powerKw)||0));
        if(known)known.power=Math.max(known.power,power);
        else list.push({id,...code,station,power,day:text(station.updatedAt||station.status?.updatedAt).slice(0,10)});
      }
    }
    const near=(p,q)=>{
      const a=p.station,b=q.station,metres=Math.hypot((a.latitude-b.latitude)*111320,(a.longitude-b.longitude)*111320*Math.cos(a.latitude*Math.PI/180));
      return metres<=TWIN_METRES||metres<=SUCCESSION_METRES&&SUCCESSIONS.some(names=>names.test(p.owner)&&names.test(q.owner));
    };
    const held=station=>{const code=siteAccess(station);return['restricted','reviewed','industrial','check'].includes(code)?code:'';};
    const parent=new Map(),root=s=>{while(parent.get(s)&&parent.get(s)!==s)s=parent.get(s);return s;},touched=new Set();
    for(const found of points.values()){
      if(new Set(found.map(p=>p.owner)).size<2)continue;
      // The record that knows the power describes the point, then the latest one.
      found.sort((a,b)=>Number(b.power>0)-Number(a.power>0)||(a.day<b.day?1:a.day>b.day?-1:0)||
        Number(/^FR(?:ALLEGO|GSPP)$/u.test(a.owner))-Number(/^FR(?:ALLEGO|GSPP)$/u.test(b.owner))||(a.id<b.id?1:-1));
      const host=found[0];
      for(const twin of found.slice(1)){
        if(!near(host,twin)||held(host.station)!==held(twin.station))continue;
        const a=root(host.station),b=root(twin.station);
        if(!parent.has(a))parent.set(a,a);
        if(a!==b)parent.set(b,a);
        if(!touched.has(twin))touched.add(Object.assign(twin,{host}));
      }
    }
    if(!touched.size)return stations;
    const byStation=new Map(),emptied=new Set();
    for(const twin of touched){
      const list=byStation.get(twin.station)||new Map();list.set(twin.id,twin.host);byStation.set(twin.station,list);
      (twin.host.station.twinCodes||={})[twin.host.id]=[...new Set([...(twin.host.station.twinCodes?.[twin.host.id]||[]),twin.id].filter(id=>id!==twin.host.id))];
    }
    const bare=value=>text(value).replace(/^irve-pdc:/u,''),laneOf=offer=>offerPriceCategory({...offer,offerId:offer.id||offer.offerId});
    // What the describing record already carries, before anything is added to it.
    const own=new Map([...new Set([...touched].map(twin=>twin.host.station))].map(station=>{
      const wide=new Set(),exact=new Set();
      for(const offer of station.offers||[])if(offer.evseIds?.length)for(const id of offer.evseIds)exact.add(bare(id)+'|'+laneOf(offer));else wide.add(laneOf(offer));
      const local=new Map((station.evses||[]).flatMap(evse=>(evse.pdcIds||[]).map(id=>[text(id),text(evse.id)])));
      return[station,(id,lane)=>wide.has(lane)||exact.has(id+'|'+lane)||exact.has(local.get(id)+'|'+lane)];
    }));
    for(const [station,twins] of byStation){
      const group=new Map((station.evses||[]).map(evse=>[text(evse.id),(evse.pdcIds||[]).map(text)]));
      for(const offer of station.offers||[]){
        if(offer.connectorIds?.length)continue;
        const lane=laneOf(offer),scope=offer.evseIds?.length?new Set(offer.evseIds.flatMap(id=>group.get(text(id))||[bare(id)])):null,targets=new Map();
        for(const [id,host] of twins)if((!scope||scope.has(id))&&!own.get(host.station)(host.id,lane)){
          if(!targets.has(host.station))targets.set(host.station,[]);targets.get(host.station).push(host.id);
        }
        for(const [target,ids] of targets){
          const key=text(offer.id||offer.offerId),same=(target.offers||[]).findIndex(o=>text(o.id||o.offerId)===key);
          if(same<0)target.offers=[...(target.offers||[]),{...offer,evseIds:ids}];
          else if(target.offers[same].evseIds?.length)
            target.offers=target.offers.map((o,i)=>i===same?{...o,evseIds:[...new Set([...o.evseIds,...ids])]}:o);
        }
      }
      station.evses=(station.evses||[]).flatMap(evse=>{
        const ids=evse.pdcIds||[],kept=ids.filter(id=>!twins.has(text(id)));
        if(kept.length===ids.length)return[evse];
        return kept.length?[{...evse,pdcIds:kept,stalls:kept.length,aliases:(evse.aliases||[]).filter(alias=>!twins.has(bare(alias)))}]:[];
      });
      if(!station.evses.length)emptied.add(station);
    }
    // What is left of each record stays on the card of the same place.
    const names=new Map();
    for(const station of new Set([...touched].flatMap(twin=>[twin.station,twin.host.station]))){
      const r=root(station);if(!names.has(r))names.set(r,text(r.id));station.twinSiteKey=names.get(r);
    }
    for(let i=stations.length-1;i>=0;i--)if(emptied.has(stations[i]))stations.splice(i,1);
    return stations;
  }
  // One card is one arrival. Records of a site sit a few metres apart, so their
  // own road routes differ by minutes and by battery used: the same tariff then
  // gave two prices. Every record of the site takes its shortest known route.
  function sharedSiteRoutes(stations,routes,baseKey){
    if(!Object.keys(routes||{}).length)return routes||{};
    const keys=new Map((stations||[]).map(station=>[station.id,text(baseKey?.(station)||station.id)]));
    const sites=physicalSiteGroups(stations,station=>keys.get(station.id)),best=new Map(),shared={...routes};
    const keyOf=id=>sites.get(text(id))?.key||keys.get(id);
    // A real route of the site always wins over an estimate.
    const shorter=(a,b)=>Number(Boolean(a.estimated))-Number(Boolean(b.estimated))||num(a.distanceKm)-num(b.distanceKm)||(num(a.driveMinutes)??Infinity)-(num(b.driveMinutes)??Infinity);
    for(const {id} of stations||[]){
      const route=routes[id];if(num(route?.distanceKm)==null)continue;
      const key=keyOf(id),known=best.get(key);
      if(!known||shorter(route,known)<0)best.set(key,route);
    }
    for(const {id} of stations||[]){const route=best.get(keyOf(id));if(route)shared[id]=route;}
    return shared;
  }
  // Only 80 stations per search get a real road route. Without one, the energy
  // spent on the way counted as zero and the station looked cheaper than the
  // others. It takes the road/straight-line ratio of its nearest routed stations.
  // A road can not be shorter than the straight line: the road service then stopped at the
  // nearest road it can reach, on this side of the sea (Tarifa to Tangier: 15 km for 50).
  // Such a station keeps the straight line, said as such, and no driving time.
  function estimatedRoutes(stations,routes,origin,session={}){
    const median=list=>{const v=list.filter(x=>x!=null).sort((a,b)=>a-b);return v.length?(v[(v.length-1)>>1]+v[v.length>>1])/2:null;};
    const consumption=num(session?.consumptionKwhPer100Km),known=[],missing=[],out={...(routes||{})};
    for(const station of stations||[]){
      const line=straightLineDistanceKm(origin,station),route=out[station.id],km=num(route?.distanceKm);
      if(line==null)continue;
      if(km!=null&&line-km>2&&km<line*.9)out[station.id]={distanceKm:line,driveMinutes:null,detourKm:null,detourMinutes:null,provider:'tcc-estimate',rawId:null,estimated:'straight',
        approachEnergyKwh:consumption>0?line*consumption/100:null};
      else if(km==null)missing.push([station,line]);
      else if(line>=.3&&km>0)known.push({station,ratio:Math.min(3,Math.max(1,km/line)),pace:num(route.driveMinutes)==null?null:num(route.driveMinutes)/km});
    }
    for(const [station,line] of missing){
      const near=known.map(k=>[straightLineDistanceKm({lat:station.latitude,lon:station.longitude},k.station),k]).sort((a,b)=>a[0]-b[0]).slice(0,5).map(x=>x[1]);
      const distanceKm=line*(median(near.map(k=>k.ratio))??1.3),pace=median(near.map(k=>k.pace));
      out[station.id]={distanceKm,driveMinutes:pace==null?null:distanceKm*pace,detourKm:null,detourMinutes:null,provider:'tcc-estimate',rawId:null,estimated:true,
        approachEnergyKwh:consumption>0?distanceKm*consumption/100:null};
    }
    return out;
  }
  const officialPdcId=id=>/^[A-Z]{2}[\s*.-]?[A-Z0-9]{3}[\s*.-]?E[A-Z0-9\s*.-]{3,}$/iu.test(text(id));
  function inPhysicalSite(row,sites){
    const site=sites?.get(text(row.station?.id));
    return site?{...row,station:{...row.station,siteGroupKey:site.key,...(site.name?{siteName:site.name}:{}),...(site.mixed?{siteAccessMixed:true}:{})}}:row;
  }
  function venissieuxPdc(entry){
    const p=text(entry.id);
    // Only the ten audited pairs share a display key. Offers still evaluate
    // against the original EVSE, operator, power and tariff scope of each row.
    const suffix=p.startsWith('FRALLEGO')?p.slice(8):null;
    return venissieuxTech.has(suffix)?{...entry,id:'FREVCE'+suffix}:entry;
  }
  function displayPdcForSite(entry,site){
    const alias=site?.points?.exec(accessRef(entry.id))?.[1];
    // The raw EVSE group stays attached to its own tariff and provenance.
    return alias?{...entry,id:site.key+'|'+alias}:entry;
  }
  function stationCards(variants,subscriptions=[],summaryOnly=false,include=true,venissieux=null){
    const cards=new Map(),lanes=cardLanes(subscriptions);
    for(const [index,row] of (variants||[]).entries()){
      const station=row?.station||{},id=text(station.id||station.canonicalId||station.stationId);
      // A missing identifier must never merge two stations by name or location.
      const isVenissieux=venissieux&&[venissieux.old,venissieux.current].includes(id);
      const site=isVenissieux?venissieuxSite:reviewedPhysicalSite(station);
      const key=!summaryOnly&&site?'FR|site:'+site.key:!summaryOnly&&station.siteGroupKey?station.siteGroupKey:!summaryOnly&&station.sharedSiteKey?station.sharedSiteKey:id?text(station.countryCode)+'|'+id:'unidentified:'+index;
      const scopedDisplayPdc=key.startsWith('NL|reviewed-local-pdc:');
      const scopedFrancePdc=key.startsWith(franceProof.TAG);
      const scopedSite=key.startsWith(SITE_TAG);
      const configKey=evse=>scopedSite?JSON.stringify([evse.siteStationId||id,text(evse.id||evse.evseId),[...(evse.pdcIds||[])].sort()]):scopedFrancePdc?
        JSON.stringify([text(evse.id||evse.evseId),[...(evse.pdcIds||[])].sort()]):text(evse.id||evse.evseId);
      let card=cards.get(key);
      if(!card){card={station:scopedSite?{...station,evses:(station.evses||[]).map(evse=>({...evse,siteStationId:id}))}:station,stationKey:key,zoneIds:new Set(),variants:[],powerGroups:[],pdcIds:new Set(),bestChoice:null,rankingChoices:[],
        evaluation:null,total:null,costPerKm:null,score:row.score,route:row.route,
        distanceKm:row.distanceKm,distanceEstimated:row.distanceEstimated,...(isVenissieux?{venissieux}:{})};cards.set(key,card);}
      // Keep the station-wide view independent from the selected cheapest PDC.
      // Input variants contain only the EVSE/connector subset evaluated upstream.
      if(!summaryOnly&&card.variants.length&&isVenissieux&&card.station.id!==station.id){
        // Station-local EVSE configuration keys are reused across revisions.
        // Never combine old local keys into the preferred current station.
        if(id===venissieux.current)card.station=station;
      }else if(!summaryOnly&&card.variants.length&&scopedDisplayPdc){
        if(!card.zoneIds.has(id))card.station={...card.station,evses:[...(card.station.evses||[]),...(station.evses||[])]};
      }else if(!summaryOnly&&card.variants.length){
        const evses=new Map((card.station.evses||[]).map(evse=>[configKey(evse),evse]));
        for(const evse of scopedSite?(station.evses||[]).map(evse=>({...evse,siteStationId:id})):station.evses||[]){
          const id=configKey(evse);
          if(!evses.has(id)){evses.set(id,evse);continue;}
          const previous=evses.get(id);
          const connectors=new Map((previous.connectors||[]).map(connector=>[
            text(connector.id||connector.connectorId)||[text(connector.kind),text(connector.powerKw)].join('|'),connector]));
          for(const connector of evse.connectors||[]){
            const connectorId=text(connector.id||connector.connectorId)||[text(connector.kind),text(connector.powerKw)].join('|');
            if(!connectors.has(connectorId))connectors.set(connectorId,connector);
          }
          evses.set(id,{...previous,connectors:[...connectors.values()]});
        }
        card.station={...card.station,evses:[...evses.values()]};
      }
      if(!summaryOnly&&id)card.zoneIds.add(id);
      const grouped=evaluationLanes(row.evaluation);
      // A lane can be priced only if it contains a priced candidate. Keep all
      // candidates in that lane for the per-PDC ambiguity and scope checks.
      const rankable=lanes.filter(lane=>grouped.get(lane)?.some(pricedItem));
      if(summaryOnly&&!rankable.length)continue;
      // The summary only needs the minima across PDCs. Once this variant
      // was scoped and evaluated, a non-empty lane varies by PDC only for
      // ambiguous identities or a per-PDC congestion selection.
      const sharedRanking=summaryOnly&&station.evses?.length>0&&
        !(station.offers||[]).some(offer=>offer.metadata?.tariffAmbiguous)&&
        !rankable.some(lane=>grouped.get(lane).some(item=>item.congestion?.available));
      const entries=sharedRanking?[{evses:station.evses}]:pdcEntries(row).map(entry=>scopedDisplayPdc||scopedSite&&!officialPdcId(entry.id)?
        {...entry,id:JSON.stringify([id,entry.id])}:isVenissieux?venissieuxPdc(entry):displayPdcForSite(entry,site));
      let group;
      if(!summaryOnly){
        card.variants.push(row);
        const kind=text(row.powerLine?.kind||connectorKind((station.evses||[]).flatMap(evse=>evse.connectors||[])[0]||{})).toUpperCase();
        const power=num(row.powerLine?.powerKw??row.displayPowerKw);
        const groupKey=kind+'|'+String(power);
        group=card.powerGroups.find(item=>item.key===groupKey);
        if(!group){group={key:groupKey,kind,powerKw:power,variants:[],pdcIds:new Set()};card.powerGroups.push(group);}
        group.variants.push({...row,pdcEntries:entries});
      }
      for(const pdc of entries){
        if(group){card.pdcIds.add(pdc.id);group.pdcIds.add(pdc.id);}
        const scoped=sharedRanking?station:{...station,evses:pdc.evses};
        for(const lane of rankable){
          const state=tariffLaneState(row.evaluation,scoped,lane,grouped.get(lane));
          if(state.status!=='priced'||!pricedItem(state.item))continue;
          const effective=state.item.congestion?.available?
            adjustedItem(state.item,congestionLaneKey(scoped,row.evaluation,lane),row.evaluation.recoveredKm,include):state.item;
          const total=num(effective.total);
          if(total==null)continue;
          const costPerKm=num(effective.costPerRecoveredKm);
          card.rankingChoices.push(summaryOnly?{costPerKm,score:row.score}:{row,pdc,lane,total,costPerKm,score:row.score});
          // At the same price, the best option is the quickest one.
          const gap=card.bestChoice?total-card.bestChoice.total:-1,minutes=choice=>num(choice?.plan?.chargingMinutes)??Infinity;
          if(gap<-1e-6||Math.abs(gap)<=1e-6&&minutes(row)<minutes(card.bestChoice.row)){
            card.bestChoice={row,pdc,station:scoped,item:effective,lane,total};
            card.evaluation={...row.evaluation,best:effective};
            card.total=total;card.costPerKm=costPerKm;
            card.score=row.score;card.route=row.route;card.distanceKm=row.distanceKm;
            card.distanceEstimated=row.distanceEstimated;
          }
        }
      }
    }
    if(summaryOnly)return [...cards.values()];
    return [...cards.values()].map(card=>{
      card.pointCount=card.pdcIds.size;
      card.zoneIds=[...card.zoneIds];
      card.powerGroups.sort((a,b)=>a.kind.localeCompare(b.kind)||a.powerKw-b.powerKw);
      delete card.pdcIds;
      for(const group of card.powerGroups){group.pointCount=group.pdcIds.size;delete group.pdcIds;}
      return card;
    });
  }

  function directSubscriptionApplies(source,item,pdc){
    if(!source||source.kind!=='subscription'||source.subscriptionId!==item.subscriptionId)return false;
    const metadata=source.metadata||{};
    // Only subscriptions with evidence that they belong to the operator's own channel.
    const belib=['belib-resident','belib-nonresident'].includes(source.subscriptionId)&&
      metadata.network==='Belib'&&metadata.verifiedScope==='exact_evse'&&source.evseIds?.length;
    const electra=ELECTRA_PLUS_PLANS.some(plan=>plan.id===source.subscriptionId)&&
      text(metadata.baseOfferId).startsWith('electra-direct-exact:')&&metadata.verified===true;
    if(!belib&&!electra)return false;
    const tokens=[pdc.id,...pdc.evses.flatMap(evse=>[evse.id,evse.evseId,evse.officialEvseId,...(evse.aliases||[])])];
    const connectors=pdc.evses.flatMap(evse=>(evse.connectors||[]).map(c=>c.id||c.connectorId));
    return offerAppliesToEvseGroup(source,tokens,connectors);
  }
  function powerLaneSummary(group,lane,fxRates,include,selectedSubscriptions=[]){
    const station=group.variants[0]?.station;
    const states=group.variants.flatMap(row=>row.pdcEntries.map(pdc=>{
      const scoped={...row.station,evses:pdc.evses};
      const read=category=>{
        const state=tariffLaneState(row.evaluation,scoped,category);
        if(state.item?.congestion?.available)state.item=adjustedItem(state.item,congestionLaneKey(scoped,row.evaluation,category),row.evaluation.recoveredKm,include);
        return state;
      };
      if(lane==='direct'){
        const applicable=[...new Set(selectedSubscriptions)].map(id=>read('subscription:'+id))
          .filter(state=>state.status==='priced'&&directSubscriptionApplies(
            scoped.offers?.find(offer=>text(offer.id||offer.offerId)===text(state.item.offerId)),state.item,pdc))
          .sort((a,b)=>a.item.total-b.item.total);
        if(applicable.length)return {...applicable[0],subscribed:true};
      }
      return read(lane);
    }));
    if(!states.length||states.every(state=>state.status==='missing'))return'Prix non disponible';
    if(states.every(state=>state.status==='priced')){
      // Offer identities remain per PDC, but do not imply different scenario totals.
      const signatures=new Set(states.map(({item,subscribed})=>JSON.stringify([
        Boolean(subscribed),text(item.currency).toUpperCase(),text(item.targetCurrency||'EUR').toUpperCase(),
        num(item.total),displayAmount(item,fxRates,station)
      ])));
      if(signatures.size===1){
        const fees=new Set(states.map(({item})=>item.congestion?.feeAmount));
        const fee=states[0].item.congestion?.feeAmount;
        const note=fees.size===1&&fee>0?' · '+(include?'dont ':'hors ')+formatCurrencyAmount(inStationCurrency(states[0].item,station,fxRates).congestion.feeAmount,inStationCurrency(states[0].item,station,fxRates).targetCurrency)+' de congestion':'';
        return 'Prix calculé · '+displayAmount(states[0].item,fxRates,station)+(states[0].subscribed?' · avec abonnement':'')+note;
      }
    }
    if(states.every(state=>state.status==='ambiguous'||state.status==='unresolved')){
      // The charge itself has a price: only what the operator asks after it is unknown.
      const bases=states.map(state=>(state.offers||[]).map(offer=>offer.postChargeScenario)).flat();
      const known=bases.length&&bases.every(Boolean)?new Set(bases.map(base=>formatCurrencyAmount(chargeOnly(base),base.currency))):null;
      const spans=states.map(state=>state.span),shown=new Set(spans.map(span=>span&&spanLabel(span,fxRates,station)));
      return known?.size===1?[...known][0]+withoutFee(bases[0]):known?'Total à confirmer':shown.size===1&&spans[0]?[...shown][0]+' · plusieurs prix publiés':'Tarif incalculable';
    }
    return'Tarifs selon PDC · voir détails';
  }
  function evseIdentityLabels(evses){
    const unique=values=>[...new Set(values.map(text).filter(Boolean))];
    const official=unique(evses.map(evse=>evse.officialEvseId));
    const source=unique(evses.filter(evse=>!text(evse.officialEvseId)).map(evse=>evse.sourceEvseId));
    const internal=unique(evses.filter(evse=>!text(evse.officialEvseId)&&!text(evse.sourceEvseId))
      .map(evse=>evse.id));
    return [official.length?'EVSE_ID officiel : '+official.join(', '):null,
      source.length?'Identifiant EVSE source : '+source.join(', '):null,
      internal.length?'Clé interne : '+internal.join(', '):null].filter(Boolean).join(' · ')||
      'Identifiant EVSE non fourni';
  }
  // Lowest charge whose only unknown part is what the operator asks once the car stays plugged in.
  function chargeOnlyLabel(rows){
    const known=rows.flatMap(row=>row.evaluation?.incomplete||[]).map(item=>item.postChargeScenario).filter(base=>base&&Number.isFinite(base.base));
    if(!known.length||new Set(known.map(base=>base.currency)).size!==1)return null;
    return 'Dès '+formatCurrencyAmount(Math.min(...known.map(chargeOnly)),known[0].currency)+withoutFee(known[0]);
  }
  // The narrowest answer the card can give when each tariff has its amount but none is known to apply.
  function spanOnlyLabel(rows,subs,fxRates){
    const spans=rows.flatMap(row=>(row.pdcEntries||[]).flatMap(pdc=>cardLanes(subs).map(lane=>tariffLaneState(row.evaluation,{...row.station,evses:pdc.evses},lane).span))).filter(Boolean);
    const [lowest]=spans.sort((a,b)=>Number(a.low.total)-Number(b.low.total));
    return lowest?spanLabel(lowest,fxRates,rows[0]?.station)+' · plusieurs prix publiés':null;
  }
  function renderStationCard(card,index,area,include=area?.includeCongestionFees!==false){
    const station=card.station,best=card.bestChoice,zoneIds=card.zoneIds||[],fx=area?.displayFxRates||{},subs=area?.selectedSubscriptions||[],catalogueDate=catalogueDateCaption(station);
    const laneNames={direct:'Direct',electra:'Electra',electroverse:'Electroverse'};
    const bestLabel=best?(laneNames[best.lane]||(best.lane.startsWith('subscription:')?(ELECTRA_PLUS_PLANS.find(plan=>plan.id===best.item.subscriptionId)?.label||text(best.item.provider)||best.lane.slice(13))+' · abonnement':best.lane))+' · '+powerLabel(best.row.powerLine?.kind,best.row.powerLine?.powerKw):
      card.variants.some(row=>(row.station?.unparsedOffers||[]).some(offer=>offer.calculationStatus==='not_evaluated')||
        [row.evaluation?.best,...(row.evaluation?.alternatives||[]),...(row.evaluation?.incomplete||[])].some(Boolean))?chargeOnlyLabel(card.variants)||spanOnlyLabel(card.variants,subs,fx)||'Tarif incalculable':'Prix non disponible';
    const locked=!!area?.query?.session?.disconnectAt||!!area?.hasEndTime;
    const keys=locked?[]:congestionKeys(card,subs);
    const toggle=keys.length?'<label style="display:inline-flex;align-items:center;gap:7px;min-height:36px;font-size:13px;cursor:pointer">'+
      '<input class="v9-card-congestion" type="checkbox" style="width:18px;height:18px;margin:0;accent-color:#f4a64a" '+(include?'checked ':'')+
      'aria-label="Aperçu avec congestion pour '+esc(stationDisplayName(station))+'">Aperçu avec congestion</label>'+
      '<small style="flex-basis:100%">Simulation en cas de congestion · classement inchangé</small>':'';
    const powerHtml=card.powerGroups.map(group=>{
      const lanes=[['direct','Direct','#f4a64a'],['electra','Electra','#74d7ec'],['electroverse','Electroverse','#c9b3f4']];
      const holdsBest=!!best&&group.variants.some(row=>row.powerLine===best.row.powerLine&&row.evaluation===best.row.evaluation),bestLane=best?.lane.startsWith('subscription:')?'direct':best?.lane;
      const summary='<span class="v9-power-lane-grid">'+lanes.map(([id,label,color])=>{
        const amount=powerLaneSummary(group,id,fx,include,subs);
        return'<span class="v9-power-lane'+(holdsBest&&id===bestLane?' v9-lane-best':'')+(amount==='Prix non disponible'?' v9-lane-none':'')+'" style="border-color:'+color+'"><b>'+label+'</b><small>'+amountHtml(amount)+'</small></span>';
      }).join('')+'</span>';
      const byPdc=new Map();
      for(const row of group.variants)for(const pdc of row.pdcEntries){
        const variants=byPdc.get(pdc.id)||[];variants.push({row,pdc});byPdc.set(pdc.id,variants);
      }
      const pdcs=[...byPdc.values()].map(variants=>{
        const pdc=variants[0].pdc,allEvses=variants.flatMap(item=>item.pdc.evses);
        const connectors=[...new Set(allEvses.flatMap(evse=>(evse.connectors||[]).map(connector=>
          [text(connector.plugName||connector.type||connector.standard||connector.plugType||connector.kind||'Prise'),
            unverifiedAcPower(connector.kind,connector.powerKw)?'puissance à vérifier':num(connector.powerKw)!=null?connector.powerKw+' kW':''].filter(Boolean).join(' · '))))];
        const evseIdentity=evseIdentityLabels(allEvses);
        const formerCodes=[...new Set(variants.flatMap(item=>item.row.station.twinCodes?.[item.pdc.label]||[]))];
        const status=allEvses.map(evse=>text(evse.status?.state||evse.status?.value||
          (typeof evse.status==='string'?evse.status:null)||variants[0].row.station.status?.state)).filter(Boolean);
        const source=text(allEvses[0]?.sourceId||allEvses[0]?.provenance?.sourceId)||stationBaseSource(variants[0].row.station);
        const tariffs=variants.map(({row,pdc})=>{
          const scoped={...row.station,evses:pdc.evses};
          const plug=[...new Set(pdc.evses.flatMap(evse=>(evse.connectors||[]).map(connector=>
            text(connector.plugName||connector.type||connector.standard||connector.plugType||({EF:'Prise domestique'}[evseSocketLabel(evse)])||evseSocketLabel(evse)||connector.kind))))].filter(Boolean).join(' / ');
          return(variants.length>1?'<div class="small" style="margin-top:8px">Prise : '+esc(plug||group.kind)+'</div>':'')+
            renderTariffs(row.evaluation,scoped,fx,subs,locked,include,afterCharge(row.plan,area?.arrival));
        }).join('');
        return'<details class="v9-pdc-detail"><summary><b>'+esc(pdc.label)+'</b> · '+esc(connectors.join(' / ')||(group.powerKw==null?'Puissance non renseignée':unverifiedAcPower(group.kind,group.powerKw)?powerLabel(group.kind,group.powerKw):group.kind+' '+group.powerKw+' kW'))+'</summary>'+
          registerWording(variants[0].row.station)+
          '<div class="small">'+esc(evseIdentity)+' · Statut : '+esc([...new Set(status)].join(', ')||'non renseigné')+' · Source : '+esc(source)+'</div>'+
          (formerCodes.length?'<div class="small">Prise aussi déclarée sous le code '+esc(formerCodes.join(', '))+' : une seule prise, prix réunis.</div>':'')+
          tariffs+'</details>';
      }).join('');
      return'<details class="v9-power-group"><summary><b>'+esc(group.powerKw==null?'Puissance non renseignée':powerLabel(group.kind,group.powerKw))+'</b> · '+(group.pointCount>0?group.pointCount+' PDC':'Nombre de PDC non renseigné')+powerBatteryLabel(group)+summary+'</summary>'+
        '<div class="v9-power-content">'+pdcs+'</div></details>';
    }).join('');
    return'<article class="box v9-result-card" data-v9-card-key="'+esc(card.stationKey)+'" data-v9-station-id="'+esc(station.id||station.canonicalId||station.stationId||'')+'" data-v9-zone-ids="'+esc(zoneIds.join(' '))+'" style="margin-top:10px">'+
      '<div style="display:flex;align-items:center;justify-content:space-between;gap:4px 10px;flex-wrap:wrap"><b>'+(index+1)+'. '+esc(stationDisplayName(station))+'</b>'+toggle+'</div><div class="small">'+esc(operatorDisplayName(station.physicalOperator?.name)||'Opérateur inconnu')+' · '+(card.pointCount>0?card.pointCount+' PDC':'Nombre de PDC non renseigné')+'</div>'+
      '<div class="small">'+esc(station.address||station.countryCode||'Localisation non renseignée')+'</div>'+openingHtml(card,area?.arrival)+
      '<div class="v9-station-meta"><div class="small">Base source : '+esc(stationBaseSource(station))+
      (catalogueDate?' · '+esc(catalogueDate):'')+'</div>'+
      (zoneIds.length>1?'<div class="small">'+zoneIds.length+' fiches source regroupées · positions d’origine conservées</div>':'')+
      '<div class="small v9-site-access">'+esc(accessNotes[station.siteAccessMixed?'mixed':siteAccess(station)])+'</div>'+
      renderStationLinks(zoneIds.length>1&&best?.station?best.station:station)+'</div>'+
      '<div class="v9-station-best"><span><b>Meilleure option</b><br>'+esc(bestLabel)+'</span>'+
      (best?'<span class="v9-best-amount">'+amountHtml(displayAmount({...best.item,total:best.total},fx,best.station||station))+'</span>':'')+'</div>'+powerHtml+
      '<div class="v9-station-facts">'+
      (best&&num(best.row.plan?.chargingMinutes)!=null?'<div class="small">Charge estimée : '+esc(formatMinutes(best.row.plan.chargingMinutes))+'</div>':'')+
      (area?.arrival?.stayMinutes?'<div class="small v9-plugged-time">Branché '+esc(formatMinutes(area.arrival.stayMinutes)+', de '+area.arrival.time+' à '+area.arrival.unplug)+
        (best?.item?.result?.complete===true&&afterCharge(best.row.plan,area.arrival)>=1&&nothingAfterCharge(feeBreakdown(best.item.result.components))?' · rien de plus à payer après la charge d’après ce tarif':'')+'</div>':'')+
      (Number.isFinite(card.distanceKm)?'<div class="small">'+card.distanceKm.toFixed(1).replace('.',',')+(card.distanceEstimated==='road'?' km (distance estimée)':card.distanceEstimated?' km à vol d’oiseau':' km')+'</div>':'')+
      '</div>'+renderCostPerKm(card,fx)+'</article>';
  }

  function renderStationLinks(station){
    const lat=num(station?.latitude),lon=num(station?.longitude),date=text(station?.status?.updatedAt);
    const staticIrve=station?.countryCode==='FR'&&station.status?.state==='unknown'&&station.status?.sourceId==='france-national';
    const ficheDate=staticIrve&&/^\d{4}-\d{2}-\d{2}$/u.test(date)&&
      station.provenance?.some(p=>p.sourceId==='france-national'&&text(p.sourceStationId));
    const dateLabel=staticIrve?(ficheDate?'Fiche IRVE mise à jour le ':''):'Statut relevé le ';
    const maps=lat!=null&&lon!=null?'https://maps.google.com/maps?daddr='+encodeURIComponent(lat+','+lon):null;
    let tesla=null;
    try{const url=new URL(text(station?.teslaUrl));if(url.protocol==='https:'&&/^(www\.)?tesla\.com$/i.test(url.hostname))tesla=url.href;}catch(_){ }
    return'<div class="small v9-station-links">'+(isTeslaStation(station)?'<span title="Source Tesla distincte des bases nationales">Réseau Tesla · '+esc(stationBaseSource(station))+'</span> · ':'')+
      (date&&dateLabel?dateLabel+'<time datetime="'+esc(date)+'" title="MAJ '+esc(date)+'">'+esc(sourceDateLabel(date))+'</time> · ':'')+
      (maps?'<a href="'+esc(maps)+'" target="_blank" rel="noopener noreferrer">Itinéraire Google Maps</a>':'')+
      (tesla?' · <a href="'+esc(tesla)+'" target="_blank" rel="noopener noreferrer">Fiche Tesla</a>':'')+'</div>';
  }
  function renderCandidate(w,area,rows,originLabel){
    const results=w.document.getElementById('results'),routeStatus=w.document.getElementById('routeStatus');if(!results)throw new Error('stable results container missing');
    if(routeStatus)routeStatus.innerHTML='<span class="good">'+rows.length+' station'+(rows.length>1?'s':'')+' classée'+(rows.length>1?'s':'')+' autour de '+esc(originLabel)+'.</span>';
    renderMissingSources(w,area);
    visibleSearches.delete(w);
    const uncertain=[...new Set((area.held||[]).map(x=>[x.name,x.address,x.reason].filter(Boolean).join(' · ')))];
    const accessPanel=uncertain.length?'<details class="box v9-access-review"><summary>Accès à vérifier · hors classement</summary><ul>'+
      uncertain.slice(0,60).map(line=>'<li>'+esc(line)+'</li>').join('')+
      (uncertain.length>60?'<li>et '+(uncertain.length-60)+' autres sites</li>':'')+'</ul></details>':'';
    if(!rows.length){scenarioBoards.delete(results);renderMapSummary(w,area,rows);results.innerHTML='<div class="warn">Aucune station V9 exploitable pour cette recherche.</div>'+accessPanel;return;}
    const preview=area?.preproductionCandidate;
    const previewBanner=preview?'<div class="small box" role="status"><b>Préproduction isolée · données candidates non publiées</b> · tarifs bruts non évalués : exclus du classement et des coûts simulés.'+
      (preview.status==='partial_failure'?' · Sources refusées : '+esc((preview.rejected||[]).map(r=>r.source).join(', ')||'voir journal'):'')+'</div>':'';
    const matching=Number(area?.diagnostics?.sourceStationCount),offset=Number(area?.query?.stationOffset)||0,shown=Number(area?.stations?.length),
      limitedBanner=Number.isFinite(matching)&&matching>shown?'<div class="small box" role="status"><b>Recherche paginée</b> · stations '+esc(offset+1)+' à '+esc(offset+shown)+' sur '+esc(matching)+'. Les autres sont accessibles avec la pagination.</div>':'';
    const batchSize=20,initial=Math.min(rows.length,Math.max(batchSize,area.revealCount||0));
    // A preview never mutates the ranked rows, map, page or other cards.
    visibleSearches.set(w,{locked:area.hasEndTime,preview(el,include){
      const index=rows.findIndex(c=>c.stationKey===el.dataset.v9CardKey);
      if(index<0)return;
      const opened=[...el.querySelectorAll('details')].map(d=>d.open);
      const [preview]=stationCards(rows[index].variants,area.selectedSubscriptions,false,include,rows[index].venissieux);
      const template=w.document.createElement('template');
      template.innerHTML=renderStationCard(preview,offset+index,area,include);
      const fresh=template.content.firstElementChild;
      fresh.querySelectorAll('details').forEach((d,i)=>{d.open=!!opened[i];});
      el.replaceWith(fresh);
      fresh.querySelector('.v9-card-congestion')?.focus({preventScroll:true});
    }});
    const assumedTargetBanner=area?.assumedFullTarget?'<div class="small box" role="status">Aucune cible saisie : recharge simulée jusqu’au débranchement ou jusqu’à 100 %, selon ce qui arrive en premier.</div>':'';
    if(area.scenarioBoard)scenarioBoards.set(results,area.scenarioBoard);
    else scenarioBoards.delete(results);
    const scenarioPanel='<details class="box v9-scenario-ranking" hidden><summary><b>Offres à compléter et simulations</b></summary>'+
      '<p class="small">Toutes les offres de cette recherche dont seul le supplément après charge reste à confirmer. Les bases et les estimations sont triées séparément, par devise, sans changer le classement vérifié.</p>'+
      '<div class="v9-scenario-editor"></div><div class="v9-scenario-ranking-list" tabindex="-1"></div></details>';
    results.innerHTML=previewBanner+limitedBanner+assumedTargetBanner+scenarioPanel+accessPanel+
      '<div class="small box"><b>Classement des totaux vérifiés</b> · Les prises sans total vérifié restent consultables.</div>'+
      rows.slice(0,initial).map((row,i)=>renderStationCard(row,offset+i,area)).join('')+
      (initial<rows.length?'<button type="button" class="secondary v9-more-stations" style="margin-top:12px">Afficher les stations suivantes · '+initial+' / '+rows.length+'</button>':'')+
      (offset>0||offset+shown<matching?'<nav class="v9-page-nav" aria-label="Pages de stations" style="display:flex;gap:8px;margin-top:12px">'+(offset>0?'<button type="button" class="secondary v9-prev-page">Page précédente</button>':'')+(offset+shown<matching?'<button type="button" class="secondary v9-next-page">Page suivante</button>':'')+'</nav>':'');
    if(initial<rows.length){
      let shown=initial;
      const more=results.querySelector('.v9-more-stations');
      more.addEventListener('click',()=>{
        const next=Math.min(rows.length,shown+batchSize);
        more.insertAdjacentHTML('beforebegin',rows.slice(shown,next).map((row,i)=>renderStationCard(row,offset+shown+i,area)).join(''));
        shown=next;syncCongestionInputs(w);
        renderScenarioRanking(w);
        if(shown===rows.length)more.remove();
        else more.textContent='Afficher les stations suivantes · '+shown+' / '+rows.length;
      });
    }

    syncCongestionInputs(w);renderScenarioRanking(w);
    renderMapSummary(w,area,rows);
  }


  function areaFiltersFromInputs(input){
    return{
      ...(input?.operatorIds?.length?{operatorIds:input.operatorIds.slice()}:{}),
      ...(input?.connectorKinds?.length?{connectorKinds:input.connectorKinds.slice()}:{}),
      ...(input?.minPowerKw!=null?{minPowerKw:Number(input.minPowerKw)}:{}),
      ...(input?.maxPowerKw!=null?{maxPowerKw:Number(input.maxPowerKw)}:{})
    };
  }
  // Land borders of the covered countries: « A-B:lat,lon … », Natural Earth 1:10m simplified to 2.5 km by scripts/build_borders.mjs.
  const LAND_BORDERS=[
    'AD-ES:42.59,1.43 42.53,1.41 42.50,1.45 42.49,1.41 42.43,1.45 42.50,1.71',
    'AD-FR:42.50,1.71 42.56,1.77 42.61,1.72 42.65,1.53 42.59,1.43',
    'AT-CH:46.86,10.45 46.94,10.46 47.00,10.37 46.87,10.20 46.85,10.11 46.93,9.88 47.02,9.86 47.06,9.58',
    'AT-CH:47.26,9.52 47.41,9.65 47.53,9.55',
    'AT-DE:48.77,13.82 48.60,13.80 48.52,13.72 48.57,13.62 48.57,13.46 48.38,13.40 48.31,13.28 48.20,12.86 48.11,12.74 47.85,12.99 47.72,12.89 47.71,13.02 47.66,13.07 47.47,13.00 47.55,12.78 47.61,12.81 47.67,12.76 47.68,12.65 47.63,12.50 47.69,12.43 47.68,12.24 47.73,12.24 47.71,12.18 47.60,12.17 47.59,11.62 47.51,11.55 47.51,11.41 47.44,11.39 47.39,11.24 47.43,11.19 47.39,10.98 47.49,10.85 47.53,10.87 47.51,10.76 47.56,10.61 47.53,10.48 47.58,10.43 47.40,10.43 47.30,10.31 47.27,10.16 47.37,10.21 47.36,10.08 47.43,10.08 47.54,9.95 47.53,9.83 47.59,9.77 47.52,9.68 47.53,9.55',
    'AT-IT:46.52,13.70 46.56,13.48 46.55,13.23 46.69,12.40 46.78,12.27 46.87,12.27 46.91,12.13 46.99,12.11 47.05,12.20 47.08,12.18 46.97,11.73 47.01,11.47 46.97,11.41 46.96,11.17 46.77,11.00 46.79,10.72 46.83,10.74 46.86,10.65 46.86,10.45',
    'BE-DE:50.12,6.12 50.21,6.15 50.33,6.37 50.48,6.34 50.49,6.21 50.52,6.17 50.61,6.25 50.62,6.16 50.75,6.00',
    'BE-FR:51.09,2.52 50.96,2.61 50.85,2.59 50.73,2.77 50.70,2.89 50.75,2.95 50.78,3.13 50.67,3.25 50.53,3.27 50.49,3.36 50.52,3.48 50.49,3.50 50.48,3.61 50.30,3.70 50.35,3.76 50.34,4.01 50.26,4.12 50.27,4.19 50.13,4.13 50.13,4.18 50.06,4.21 49.98,4.13 49.94,4.47 49.99,4.66 50.08,4.68 50.16,4.82 50.14,4.87 49.96,4.78 49.91,4.86 49.79,4.86 49.80,4.97 49.69,5.17 49.69,5.26 49.61,5.30 49.60,5.40 49.50,5.46 49.54,5.79',
    'BE-LU:49.54,5.79 49.64,5.88 49.79,5.74 49.89,5.72 50.16,5.96 50.16,6.09 50.12,6.12',
    'BE-NL:51.37,4.26 51.36,4.41 51.44,4.38 51.48,4.48 51.47,4.53 51.42,4.54 51.42,4.63 51.50,4.78 51.41,4.82 51.41,4.76 51.39,4.91 51.48,5.03 51.44,5.08 51.37,5.07 51.26,5.21 51.29,5.49 51.21,5.57 51.16,5.83 51.10,5.84 50.96,5.72 50.96,5.77 50.83,5.63 50.75,5.71 50.75,6.00',
    'BE-NL:51.38,3.35 51.25,3.39 51.24,3.50 51.28,3.52 51.29,3.61 51.26,3.76 51.20,3.81 51.21,3.95 51.27,4.12 51.37,4.22',
    'CH-DE:47.53,9.55 47.67,9.18 47.65,8.90 47.72,8.80 47.69,8.72 47.76,8.71 47.79,8.65 47.76,8.62 47.80,8.58 47.76,8.46 47.69,8.39 47.64,8.46 47.66,8.61 47.59,8.56 47.62,8.52 47.58,8.42 47.62,8.23 47.56,8.04 47.59,7.82 47.54,7.68 47.56,7.61 47.60,7.66 47.58,7.59',
    'CH-FR:47.58,7.59 47.54,7.48 47.48,7.47 47.49,7.41 47.43,7.39 47.42,7.24 47.44,7.17 47.49,7.18 47.49,6.98 47.45,6.99 47.35,6.87 47.37,7.00 47.33,7.04 47.08,6.70 47.02,6.67 46.94,6.44 46.76,6.43 46.58,6.12 46.55,6.15 46.42,6.05 46.37,6.14 46.25,6.09 46.21,5.96 46.13,5.96 46.14,6.11 46.24,6.28 46.31,6.22 46.39,6.30 46.46,6.55 46.43,6.76 46.35,6.75 46.27,6.83 46.13,6.77 46.11,6.87 46.05,6.85 46.05,6.91 45.92,7.02',
    'CH-IT:45.92,7.02 45.88,7.16 45.92,7.39 45.98,7.54 45.91,7.83 45.98,7.90 46.00,7.99 46.09,8.03 46.13,8.11 46.20,8.13 46.26,8.08 46.37,8.28 46.43,8.32 46.45,8.40 46.41,8.45 46.24,8.44 46.12,8.60 46.09,8.81 46.07,8.83 45.98,8.77 45.95,8.87 45.83,8.90 45.82,9.00 45.90,9.06 45.96,8.98 46.04,9.00 46.23,9.23 46.33,9.28 46.49,9.26 46.50,9.33 46.47,9.38 46.50,9.43 46.38,9.44 46.30,9.53 46.29,9.68 46.35,9.72 46.37,9.92 46.22,10.04 46.23,10.12 46.26,10.16 46.34,10.09 46.40,10.14 46.45,10.03 46.53,10.03 46.61,10.10 46.63,10.19 46.55,10.29 46.54,10.45 46.62,10.46 46.67,10.37 46.86,10.45',
    'CH-LI:47.26,9.52 47.06,9.48 47.06,9.58',
    'CZ-DE:48.77,13.82 48.95,13.61 48.97,13.52 48.95,13.46 49.09,13.30 49.12,13.18 49.30,13.00 49.34,12.89 49.33,12.78 49.43,12.65 49.67,12.50 49.74,12.38 49.78,12.45 49.91,12.52 49.98,12.45 50.04,12.25 50.17,12.18 50.24,12.08 50.32,12.08 50.30,12.17 50.16,12.30 50.26,12.34 50.39,12.51 50.39,12.69 50.44,12.82 50.40,12.95 50.49,13.01 50.50,13.16 50.58,13.23 50.57,13.29 50.63,13.37 50.60,13.45 50.71,13.56 50.72,13.83 50.78,13.89 50.88,14.35 50.92,14.38 50.98,14.24 51.04,14.29 51.01,14.40 51.04,14.48 50.98,14.57 50.91,14.55 50.92,14.63 50.85,14.61 50.81,14.76 50.86,14.81',
    'DE-DK:54.90,8.66 54.91,8.83 54.85,9.20 54.80,9.24 54.81,9.44',
    'DE-FR:49.46,6.35 49.43,6.51 49.16,6.71 49.15,6.82 49.21,6.83 49.21,6.91 49.18,7.01 49.11,7.04 49.14,7.09 49.10,7.27 49.17,7.41 49.04,7.63 49.04,7.93 48.96,8.20 48.81,8.09 48.76,7.97 48.61,7.81 48.34,7.75 48.11,7.58 47.97,7.62 47.71,7.51 47.58,7.59',
    'DE-LU:49.46,6.35 49.58,6.36 49.70,6.49 49.80,6.50 49.84,6.30 49.89,6.22 50.05,6.10 50.12,6.12',
    'DE-NL:50.75,6.00 50.79,5.97 50.85,6.06 50.91,6.06 50.93,6.00 50.97,6.00 50.97,5.87 51.04,5.85 51.03,5.94 51.15,6.15 51.18,6.16 51.17,6.06 51.21,6.06 51.35,6.19 51.46,6.20 51.60,6.09 51.64,6.10 51.73,5.94 51.82,5.93 51.84,6.16 51.89,6.09 51.90,6.13 51.82,6.35 51.86,6.38 51.90,6.72 51.96,6.81 52.05,6.67 52.23,7.03 52.37,7.05 52.45,6.98 52.46,6.72 52.54,6.67 52.56,6.74 52.62,6.70 52.64,6.74 52.65,7.04 52.82,7.06 52.97,7.18 53.24,7.19',
    'DE-PL:53.70,14.27 53.25,14.44 53.05,14.34 52.96,14.14 52.85,14.12 52.58,14.64 52.38,14.55 52.29,14.59 52.24,14.71 52.12,14.69 52.08,14.76 51.80,14.59 51.66,14.73 51.53,14.71 51.45,14.95 51.27,15.02 51.06,14.96 50.86,14.81',
    'DE-PL:53.94,14.21 53.88,14.20',
    'DZ-MA:35.09,-2.22 35.00,-2.19 34.92,-2.00 34.86,-1.98 34.74,-1.77 34.60,-1.87 34.48,-1.70 34.37,-1.81 34.08,-1.67 33.90,-1.72 33.77,-1.70 33.70,-1.75 33.65,-1.66 33.52,-1.61 33.37,-1.68 33.24,-1.68 33.06,-1.50 32.98,-1.50 32.93,-1.56 32.74,-1.42 32.49,-1.03 32.36,-1.24 32.17,-1.31 32.16,-1.21 32.09,-1.21 32.13,-2.51 32.08,-2.88 32.05,-2.94 31.79,-2.83 31.65,-3.66 31.39,-3.67 31.34,-3.81 31.17,-3.84 31.14,-3.81 31.18,-3.73 31.09,-3.62 30.96,-3.56 30.84,-3.66 30.71,-3.65 30.63,-3.84 30.59,-4.16 30.51,-4.37 30.29,-4.62 30.18,-4.88 29.98,-5.18 29.52,-5.54 29.49,-5.64 29.52,-5.72 29.61,-5.75 29.58,-6.27 29.52,-6.70 29.45,-6.78 29.52,-7.07 29.47,-7.26 29.38,-7.35 29.38,-7.65 28.71,-8.67 27.66,-8.68',
    'ES-FR:42.43,3.18 42.47,2.93 42.41,2.69 42.37,2.64 42.34,2.66 42.35,2.55 42.33,2.53 42.43,2.28 42.42,2.14 42.35,2.01 42.44,1.93 42.50,1.71',
    'ES-FR:42.44,1.98 42.49,1.97 42.45,1.95 42.44,1.98',
    'ES-FR:42.59,1.43 42.71,1.34 42.71,1.15 42.77,1.09 42.85,0.71 42.82,0.65 42.68,0.64 42.68,0.39 42.72,0.35 42.67,0.28 42.73,0.17 42.68,-0.04 42.72,-0.12 42.80,-0.16 42.79,-0.24 42.84,-0.32 42.79,-0.42 42.81,-0.53 42.77,-0.57 42.89,-0.74 42.95,-0.76 42.95,-0.95 43.01,-1.15 43.07,-1.31 43.11,-1.29 43.09,-1.35 43.03,-1.37 43.05,-1.46 43.08,-1.49 43.17,-1.41 43.24,-1.40 43.28,-1.54 43.25,-1.61 43.30,-1.67 43.29,-1.75 43.39,-1.79',
    'ES-GI:36.14,-5.34 36.14,-5.36',
    'ES-MA:35.33,-2.95 35.29,-2.96 35.28,-2.91',
    'ES-MA:35.93,-5.40 35.85,-5.34',
    'ES-PT:37.19,-7.41 37.60,-7.52 37.73,-7.44 37.85,-7.31 37.98,-7.27 38.00,-7.16 38.04,-7.12 38.02,-7.03 38.20,-6.95 38.17,-7.10 38.45,-7.36 38.62,-7.27 38.73,-7.27 38.85,-7.06 38.91,-7.07 39.02,-6.98 39.10,-7.01 39.10,-7.16 39.17,-7.17 39.21,-7.26 39.27,-7.25 39.34,-7.33 39.46,-7.31 39.55,-7.47 39.68,-7.56 39.69,-7.02 40.01,-6.88 40.18,-7.04 40.23,-7.01 40.26,-6.88 40.36,-6.80 40.44,-6.86 40.51,-6.81 40.57,-6.85 40.86,-6.82 41.02,-6.94 41.06,-6.91 41.05,-6.82 41.27,-6.65 41.29,-6.50 41.41,-6.32 41.57,-6.20 41.66,-6.37 41.66,-6.54 41.74,-6.58 41.87,-6.53 41.88,-6.58 41.96,-6.61 41.93,-6.73 41.98,-6.82 41.94,-6.86 41.97,-6.99 41.94,-7.05 41.99,-7.16 41.88,-7.22 41.81,-7.44 41.86,-7.48 41.82,-7.61 41.87,-7.61 41.90,-7.72 41.86,-7.90 41.91,-7.91 41.82,-8.05 41.81,-8.18 41.90,-8.23 42.04,-8.09 42.07,-8.20 42.15,-8.22 42.05,-8.63 41.97,-8.75',
    'FR-IT:45.92,7.02 45.86,6.95 45.83,6.80 45.78,6.78 45.70,6.82 45.64,6.96 45.51,6.98 45.41,7.16 45.32,7.09 45.26,7.11 45.13,6.85 45.16,6.74 45.10,6.60 45.03,6.65 45.01,6.72 44.91,6.74 44.82,7.01 44.69,7.05 44.68,6.96 44.53,6.83 44.44,6.92 44.36,6.87 44.24,6.98 44.12,7.34 44.18,7.66 44.07,7.69 43.89,7.49 43.79,7.50',
    'FR-LU:49.54,5.79 49.44,5.96 49.50,6.19 49.46,6.35',
    'FR-MC:43.74,7.44 43.76,7.39 43.72,7.37',
    'GB-IE:55.07,-7.25 55.00,-7.40 54.74,-7.54 54.71,-7.77 54.73,-7.85 54.70,-7.93 54.63,-7.85 54.60,-7.71 54.53,-7.89 54.54,-8.00 54.46,-8.17 54.44,-8.16 54.29,-7.88 54.21,-7.86 54.20,-7.71 54.14,-7.61 54.15,-7.41 54.11,-7.31 54.17,-7.30 54.13,-7.28 54.20,-7.25 54.22,-7.16 54.34,-7.19 54.41,-7.02 54.35,-6.89 54.28,-6.88 54.20,-6.79 54.17,-6.64 54.07,-6.67 54.04,-6.63 54.06,-6.38 54.11,-6.36 54.10,-6.27',
    'IT-SI:46.52,13.70 46.45,13.68 46.44,13.60 46.29,13.37 46.21,13.41 46.18,13.64 46.01,13.46 45.97,13.51 45.99,13.61 45.82,13.57 45.74,13.78 45.63,13.89 45.59,13.85 45.59,13.71',
    'IT-SM:43.89,12.43 43.92,12.48 43.98,12.48 43.95,12.40 43.89,12.43',
    'IT-VA:41.90,12.45 41.90,12.45'
  ];
  // Every covered country whose land the search circle can touch, that of the departure first. The 3 km cover the simplified line.
  function countriesInReach(countryCode,origin,radiusKm,scope){
    const lat=num(origin?.lat),lon=num(origin?.lon),codes=[countryCode];
    if(lat==null||lon==null||!scope?.length)return codes;
    const kx=111.2*Math.cos(lat*Math.PI/180),ky=111.2,reach=(num(radiusKm)||0)+3;
    for(const entry of LAND_BORDERS){
      const [pair,path]=entry.split(':'),wanted=pair.split('-').filter(code=>scope.includes(code)&&!codes.includes(code));
      if(!wanted.length)continue;
      const points=path.split(' ').map(point=>{const [a,b]=point.split(',');return[(b-lon)*kx,(a-lat)*ky];});
      if(points.some(([ax,ay],i)=>{const [bx,by]=points[Math.min(i+1,points.length-1)],dx=bx-ax,dy=by-ay,t=dx||dy?Math.max(0,Math.min(1,-(ax*dx+ay*dy)/(dx*dx+dy*dy))):0;return Math.hypot(ax+t*dx,ay+t*dy)<=reach;}))codes.push(...wanted);
    }
    return codes;
  }
  // One search over several countries: each keeps its own sources, rules and tariffs, then the stations are ranked together.
  // A neighbour that can not be loaded is announced and leaves the other results in place.
  async function prepareCountries(engine,query){
    const codes=query.countryCodes||[query.countryCode];
    if(codes.length<2)return engine.prepareSearch?.(query);
    const share=Math.max(1,Math.floor((query.routingBudget??80)/codes.length));
    const settled=await Promise.allSettled(codes.map(countryCode=>engine.prepareSearch({...query,countryCode,routingBudget:share,routingConcurrency:Math.max(2,Math.floor(6/codes.length))})));
    if(settled[0].status==='rejected')throw settled[0].reason;
    const parts=[],errors=[],owner=new Map(),stations=[];
    settled.forEach((entry,index)=>{
      const countryCode=codes[index];
      if(entry.status==='rejected'){
        const failures=entry.reason?.failures?.length?entry.reason.failures:[{sourceId:'country:'+countryCode,message:text(entry.reason?.message||entry.reason)}];
        errors.push(...failures.map(failure=>({...failure,countryCode})));return;
      }
      parts.push(entry.value);errors.push(...(entry.value.full.diagnostics?.errors||[]).map(failure=>({...failure,countryCode})));
    });
    const loaded=new Set(codes.filter((_,index)=>settled[index].status==='fulfilled'));
    parts.forEach((part,index)=>{for(const station of part.full.stations){
      // The Tesla catalogue is worldwide: a station belongs to its own country's reading, or to the first one when that country is not read.
      const code=text(station.countryCode).toUpperCase(),mine=text(part.full.query?.countryCode).toUpperCase();
      if(owner.has(station.id)||(code!==mine&&(index>0||loaded.has(code))))continue;
      owner.set(station.id,part);stations.push(station);
    }});
    const joined=(areas,name)=>areas.flatMap(area=>area?.[name]||[]);
    const maps=(areas,name)=>Object.assign({},...areas.map(area=>area?.[name]||{}));
    const merge=(areas,list)=>({...areas[0],query,stations:list,operators:joined(areas,'operators'),availableOperators:[...new Map(joined(areas,'availableOperators').map(op=>[op.id,op])).values()],
      subscriptionOfferPool:joined(areas,'subscriptionOfferPool'),routingCandidates:joined(areas,'routingCandidates'),
      routes:{byStationId:Object.assign({},...areas.map(area=>area?.routes?.byStationId||{}))},
      ...(areas.some(area=>area.sessionPlans)?{sessionPlans:maps(areas,'sessionPlans'),sessionEvaluations:maps(areas,'sessionEvaluations'),stationScores:maps(areas,'stationScores'),rankedStations:joined(areas,'rankedStations')}:{}),
      diagnostics:{...areas[0].diagnostics,errors,sourceStationCount:stations.length,sources:maps(areas.map(area=>area.diagnostics),'sources')}});
    const full=merge(parts.map(part=>part.full),stations);
    full.routeResult={...parts[0].full.routeResult,byStationId:full.routes.byStationId};
    return{full,page:async(stationIds,stationOffset)=>{
      const wanted=parts.map(part=>stationIds.filter(id=>owner.get(id)===part));
      const areas=await Promise.all(parts.map((part,index)=>{
        // The search completed the routes after this loading: every country reads the same ones.
        part.full.routes=full.routes;part.full.routeResult={...part.full.routeResult,byStationId:full.routes.byStationId};
        return wanted[index].length||index===0?part.page(wanted[index],stationOffset):null;
      }));
      const known=areas.filter(Boolean),byId=new Map(joined(known,'stations').map(station=>[station.id,station]));
      return merge(known,stationIds.map(id=>byId.get(id)).filter(Boolean));
    }};
  }
  function countryQueryMode(countryCode,scope,operatorIds=[]){
    if(!scope?.length||scope.includes(countryCode))return'full';
    if(operatorIds.some(id=>text(id).toLowerCase()!=='tesla'))throw new Error(`country outside V9 shell scope: ${countryCode}`);
    return'tesla-only';
  }
  function variantMatchesFilters(row,input={}){
    const line=row?.powerLine||{},kind=text(line.kind).toUpperCase(),power=num(line.powerKw);
    return(!input.connectorKinds?.length||input.connectorKinds.includes(kind))&&
      (input.minPowerKw==null||power!=null&&power>=input.minPowerKw)&&
      (input.maxPowerKw==null||power!=null&&power<=input.maxPowerKw);
  }
  // Keep only compact ranking facts across batches; full EVSE/tariff cards live on one page.
  const searchRankingCache=new WeakMap();
  function rankingSummary(card){
    const st=card.station,best=pricedBest(card.evaluation);
    return{station:{id:st.id,sharedSiteKey:st.sharedSiteKey,...(st.twinSiteKey?{twinSiteKey:st.twinSiteKey}:{}),name:st.name,address:st.address,countryCode:st.countryCode,latitude:st.latitude,longitude:st.longitude,
      physicalOperator:st.physicalOperator,networkBrand:st.networkBrand,access:st.access,sourceStationId:st.sourceStationId,provenance:st.provenance,hasRawOffer:(st.unparsedOffers||[]).some(o=>o.calculationStatus==='not_evaluated')},
      total:card.total,costPerKm:card.costPerKm,distanceKm:card.distanceKm,distanceEstimated:card.distanceEstimated,
      score:{totalTimeMinutes:card.score?.totalTimeMinutes},
      rankingChoices:(card.rankingChoices||[]).map(c=>({costPerKm:c.costPerKm,score:{totalTimeMinutes:c.score?.totalTimeMinutes}})),
      evaluation:best?{best:{total:best.total,targetCurrency:best.targetCurrency,costPerRecoveredKm:best.costPerRecoveredKm,result:{complete:true}}}:null,
      summaryOnly:true};
  }
  async function rankedPage(w,engine,query,input,origin,selected,diagnosticOptions={}){
    const include=!!(input.hasEndTime||input.disconnectAt)||w.document?.getElementById?.('v9GlobalCongestion')?.checked!==false;
    const transport=diagnosticOptions.g66QuoteTransport;
    const arrival=arrivalOf(input);
    const franceIndex=(query.countryCodes||[query.countryCode]).includes('FR')&&!diagnosticOptions.evaluateBatch?await engine.__tccFranceProof?.():null;
    const key=JSON.stringify({...query,stationOffset:0,hasEndTime:!!input.hasEndTime,electraDirectIncludeCongestion:include,g66:transport?[diagnosticOptions.g66NationalSha256,diagnosticOptions.g66GateCodeSha]:null});
    async function evaluateRows(rows,area,compact=false,reviews=null){
      const venissieux=compact?null:venissieuxPair(rows);
      const calculate=(batch,quote)=>{
        const variants=variantsByPower(w,batch,area.effectiveSession||query.session,selected,
          {...diagnosticOptions,franceIndex,electraDirectIncludeCongestion:include,buildPostChargeScenarios:compact?'incomplete':true,...(quote?{g66QuoteTransport:quote}:{})}).filter(row=>variantMatchesFilters(row,input));
        if(reviews)collectScenarioReviews(variants,selected,reviews);
        if(!compact)return stationCards(variants,selected,false,include,venissieux);
        const cards=stationCards(variants,selected,true,true);
        // Keep both minima only where a fee can change the winning connector.
        const variable=variants.filter(v=>[v.evaluation?.best,...(v.evaluation?.alternatives||[])].some(item=>item?.congestion?.feeAmount>0));
        if(variable.length){
          const ids=new Set(variable.map(v=>v.station.id));
          const without=stationCards(variants.filter(v=>ids.has(v.station.id)),selected,true,false);
          const byId=new Map(without.map(c=>[c.station.id,rankingSummary(c)]));
          for(const card of cards)card.withoutFees=byId.get(card.station.id);
        }
        return cards;
      };
      if(!diagnosticOptions.evaluateBatch)return calculate(rows);
      // Only stations carrying a bound dynamic offer need the two-pass quote
      // protocol. Both groups keep every lane and use the same planner session.
      const dynamic=[],independent=[];
      const pairIsDynamic=venissieux&&rows.some(r=>[venissieux.old,venissieux.current].includes(r.station.id)&&r.station.offers?.some(o=>o.metadata?.g66Dynamic===true));
      for(const row of rows){
        const target=(pairIsDynamic&&[venissieux.old,venissieux.current].includes(row.station.id))||row.station.offers?.some(offer=>offer.metadata?.g66Dynamic===true)?dynamic:independent;
        target.push(row);
      }
      const cards=calculate(independent);
      if(dynamic.length)cards.push(...await diagnosticOptions.evaluateBatch(quote=>calculate(dynamic,quote)));
      return cards;
    }
    let cached=searchRankingCache.get(engine);
    if(!cached||cached.key!==key||cached.transport!==transport){
      congestionSelections.clear();
      const pending=(async()=>{
        const held=[],summaries=[],reviewedRows=[],venissieuxRows=[],reviews=new Map(),failedSources=[];let inventory=[],count=Infinity,lastYield=performance.now();
        const filterPower=Boolean(input.connectorKinds?.length||input.minPowerKw!=null||input.maxPowerKw!=null);
        const prepared=await prepareCountries(engine,query);
        if(prepared?.full?.stations)mergeTwinPoints(prepared.full.stations);
        if(prepared?.full?.routes?.byStationId){
          const full=prepared.full,byStationId=sharedSiteRoutes(full.stations,estimatedRoutes(full.stations,full.routes.byStationId,origin,full.effectiveSession||query.session),station=>{
            const site=reviewedPhysicalSite(station);
            return site?'FR|site:'+site.key:franceProof.keyFor(station,franceIndex)||sharedLocationKey(station);
          });
          full.routes={...full.routes,byStationId};
          if(full.routeResult)full.routeResult={...full.routeResult,byStationId};
        }
        const batchSize=diagnosticOptions.evaluateBatch?160:40;
        for(let offset=0;offset<count;offset+=batchSize){
          const batch=prepared?{...prepared.full,stations:prepared.full.stations.slice(offset,offset+batchSize)}:
            await engine.queryArea({...query,stationOffset:offset,stationLimit:batchSize,skipSessionEvaluation:true,omitSubscriptionOptions:true,omitMapInventory:offset>0,omitLocalRoutingCandidates:true});
          if(offset===0){
            failedSources.push(...(batch.diagnostics?.errors||[]));
            count=prepared?prepared.full.stations.length:Number(batch.diagnostics?.sourceStationCount)||batch.stations.length;
            inventory=prepared?prepared.full.stations.map(({id,name,latitude,longitude,countryCode,physicalOperator})=>({id,name,latitude,longitude,countryCode,physicalOperator})):batch.mapStations||[];
          }
          const baseRows=rowsFromArea(batch,origin).filter(({station})=>{
            const code=siteAccess(station);
            if(code==='restricted'||code==='reviewed')return false;
            if(code==='industrial'||code==='check'){
              held.push({name:stationDisplayName(station),address:station.address,reason:accessNotes[code]});
              return false;
            }
            return true;
          }),pricedStations=baseRows.filter(row=>row.station.offers?.length),unpriced=baseRows.filter(row=>!row.station.offers?.length);
          for(const row of baseRows){
            if(reviewedCatalogueAliases.has(row.station.id)||[carrefour,ibis].includes(row.station.id))reviewedRows.push(row);
            if(venissieuxRole(row.station))venissieuxRows.push(row);
          }
          const evaluated=await evaluateRows(pricedStations,batch,true,reviews);
          const byId=new Map(evaluated.map(card=>[card.station.id,{...rankingSummary(card),withoutFees:card.withoutFees}]));
          for(const row of unpriced){
            const lines=filterPower?powerLines(row):[];
            if(!filterPower||(lines.length?lines:[{kind:'UNKNOWN',powerKw:null}]).some(powerLine=>variantMatchesFilters({powerLine},input)))
              byId.set(row.station.id,rankingSummary({...row,station:{...row.station,
                sharedSiteKey:franceProof.keyFor(row.station,franceIndex)||verifiedSharedSiteKey(row.station,{forUnpricedSummary:true})},evaluation:null,total:null,costPerKm:null}));
          }
          summaries.push(...baseRows.map(row=>byId.get(row.station.id)).filter(Boolean));
          // Keep input and paint responsive while avoiding a timer for every
          // small batch. A slower device still yields after its first batch.
          if(offset+batchSize<count&&performance.now()-lastYield>=50){
            await new Promise(resolve=>setTimeout(resolve,0));lastYield=performance.now();
          }
        }
        const suppressed=reviewedCatalogueSites(reviewedRows),kept=summaries.filter(row=>!suppressed.has(row.station.id)),venissieux=venissieuxPair(venissieuxRows);
        const sites=physicalSiteGroups(kept.map(row=>row.station),station=>{
          const site=venissieux&&[venissieux.old,venissieux.current].includes(station.id)?venissieuxSite:reviewedPhysicalSite(station);
          return site?'FR|site:'+site.key:station.sharedSiteKey||station.id;
        });
        return{prepared,held,failedSources,sites,summaries:kept,venissieux,inventory,count,order:null,scenarioBoard:{reviews:new Map([...reviews].filter(([,review])=>review)),assumptions:new Map(),pages:{base:0,estimate:0}}};
      })();
      cached={key,pending,transport};searchRankingCache.set(engine,cached);
      pending.catch(()=>{if(searchRankingCache.get(engine)===cached)searchRankingCache.delete(engine);});
    }
    const calculated=await cached.pending;
    // An incomplete search is not kept: the same search must load the missing file again.
    if(calculated.failedSources.length&&searchRankingCache.get(engine)===cached)searchRankingCache.delete(engine);
    // Sorting does not change vehicle, EVSE, tariff or session inputs. Retain
    // those exact search results and rebuild only order + map page numbers.
    const rankingMode=input.rankingMode||DEFAULT_RANKING_MODE;
    function orderResults(){
      if(calculated.order?.mode===rankingMode&&calculated.order.include===include)return;
      const ranked=[],sites=new Map(),order=openFirst(rankRows(include?calculated.summaries:calculated.summaries.map(r=>r.withoutFees||r),rankingMode,calculated.summaries.length),arrival);
      for(const row of order){
        const id=row.station.id;
        const v=calculated.venissieux;
        const isVenissieux=v&&[v.old,v.current].includes(id);
        const site=isVenissieux?venissieuxSite:reviewedPhysicalSite(row.station);
        const key=site?'FR|site:'+site.key:calculated.sites.get(text(id))?.key||row.station.sharedSiteKey||id;
        const previous=sites.get(key);
        if(previous){
          previous.stationIds.push(id);
          if(isVenissieux&&id===v.current)previous.station=row.station;
          continue;
        }
        const entry={...inPhysicalSite(row,calculated.sites),stationIds:[id]};
        sites.set(key,entry);ranked.push(entry);
      }
      const ranks=new Map(ranked.map((row,index)=>[row.station.id,index]));
      calculated.order={mode:rankingMode,include,ranked,count:calculated.count,
        inventory:calculated.inventory.filter(st=>ranks.has(st.id)).map(st=>({...inPhysicalSite({station:st},calculated.sites).station,page:Math.floor(ranks.get(st.id)/160)}))};
    }
    orderResults();
    const snapshot=calculated.order,selectedRows=snapshot.ranked.slice(query.stationOffset,query.stationOffset+160);
    const stationIds=selectedRows.flatMap(row=>row.stationIds);
    const area=calculated.prepared?await calculated.prepared.page(stationIds,query.stationOffset):
      await engine.queryArea({...query,stationIds,omitMapInventory:true});
    const byId=new Map((await evaluateRows(rowsFromArea(area,origin).map(row=>inPhysicalSite(row,calculated.sites)),area)).flatMap(row=>
      (row.zoneIds?.length?row.zoneIds:[row.station.id]).map(id=>[id,row])));
    const rows=selectedRows.flatMap(row=>{
      const v=calculated.venissieux;
      if(v&&row.stationIds.includes(v.old)&&row.stationIds.includes(v.current))
        return [...new Set([byId.get(v.current),byId.get(v.old)].filter(Boolean))];
      return [byId.get(row.station.id)].filter(Boolean);
    });
    area.hasEndTime=Boolean(input.disconnectAt||input.hasEndTime);
    area.includeCongestionFees=include;area.arrival=arrival;
    area.held=calculated.held;area.failedSources=calculated.failedSources;area.sourceCatalogue=engine.__tccSources;area.mapStations=snapshot.inventory;area.mapRankingRows=snapshot.ranked;area.scenarioBoard=calculated.scenarioBoard;
    area.diagnostics={...area.diagnostics,spatialStationCount:snapshot.count,sourceStationCount:snapshot.ranked.length,globallyRankedStationCount:snapshot.ranked.length};
    return{area,rows};
  }
  async function executeV9(w,engine,cfg,input,resolved){
    if(!Number.isFinite(input.startSoc)||!Number.isFinite(input.targetSoc)||input.startSoc<0||input.targetSoc>100||!(input.targetSoc>input.startSoc))throw new Error('Renseignez les niveaux de batterie entre 0 et 100 %, avec une cible supérieure au départ.');if(!input.originText)throw new Error('origin required');
    if(cfg.mode==='candidate'&&!(input.radiusKm>0))throw new Error('unbounded radius not production-equivalent');
    if(typeof w.resolveOrigin!=='function')throw new Error('stable origin resolver unavailable');const origin=resolved?.origin??await w.resolveOrigin(input.originText),countryCode=resolved?.countryCode??await countryCodeForOrigin(w,origin),scope=cfg.engineScopeCountries||[];
    if(input.radiusKm>100)throw new Error('Le rayon maximal est de 100 km. Choisissez un rayon inférieur ou égal à 100 km.');
    const queryRadius=input.radiusKm>0?input.radiusKm:20,countryCodes=engine.prepareSearch?countriesInReach(countryCode,origin,queryRadius,scope):[countryCode];
    // From Monaco or Liechtenstein, not covered themselves, the covered neighbour answers.
    const queryMode=countryCodes.length>1?'full':countryQueryMode(countryCode,scope,input.operatorIds||[]);
    const filters=areaFiltersFromInputs(input),session=buildSession(input,countryCode);session.fxRates=engine.__tccFxRates||{};
    // Reconstruction-only injected transport. No endpoint, default opt-in,
    // serialized response cache, or public configuration is introduced here.
    const d=cfg.mode==='candidate'&&countryCode==='FR'?cfg.g66DiagnosticTransport:null;
    const diagnosticOptions=d?.enabled===true&&typeof d.quote==='function'&&
      /^[a-f0-9]{64}$/.test(d.nationalCanonicalSha256||'')&&/^[a-f0-9]{40}$/.test(d.gateCodeSha||'')?
      {g66DiagnosticEnabled:true,g66PlannerProtocol:true,g66SessionZeroTemporalProof:true,
       evaluateBatch:d.evaluate,g66NationalSha256:d.nationalCanonicalSha256,g66GateCodeSha:d.gateCodeSha,g66QuoteTransport:d.quote}:{};
    if(diagnosticOptions.g66DiagnosticEnabled){
      if(!filters.operatorIds?.length||filters.operatorIds.some(id=>text(id).toLowerCase()!=='tesla'))d.warm?.();
      session.timeZone='Europe/Paris';
      session.includeCongestionFees=input.includeCongestionFees!==false;
      if(Number.isFinite(input.postChargeMinutes)&&input.postChargeMinutes>=0)session.postChargeMinutes=input.postChargeMinutes;
    }
    if(queryMode==='tesla-only')filters.operatorIds=['tesla'];
    const selected=selectedSubscriptionsForConfig(w,cfg);
    const {area,rows}=await rankedPage(w,engine,{countryCode,...(countryCodes.length>1?{countryCodes}:{}),origin:{lat:Number(origin.lat),lon:Number(origin.lon)},radiusKm:queryRadius,filters,session,vehicleProfileId:'generic-ev-preview',selectedSubscriptions:selected,subscriptionFilters:{countryCodes,coverageMode:'any'},globalRouting:true,routingBudget:80,perOperatorFloor:2,stationLimit:160,stationOffset:Math.max(0,Math.floor(Number(input.stationOffset)||0)),sortBy:'finalCost'},input,origin,selected,diagnosticOptions);
    if(queryMode==='tesla-only'&&!area.stations?.some(isTeslaStation))throw new Error(`no Tesla V9 station in ${countryCode}`);
    area.selectedSubscriptions=selected;area.preproductionCandidate=engine.__tccPreparedCandidate||null;
    area.displayFxRates=session.fxRates;area.assumedFullTarget=input.assumedFullTarget===true;return{area,rows,origin,countryCode,queryRadius,partialRadius:!(input.radiusKm>0),selectedSubscriptions:selected};
  }

  function normalizeLegacyChrome(w){
    const d=w.document;
    for(const field of d.querySelectorAll('#compare .grid input[id], #compare .grid select[id]')){
      const label=field.previousElementSibling;
      if(label?.tagName==='LABEL'&&!label.htmlFor&&field.labels?.length===0)label.htmlFor=field.id;
    }
    const radiusInput=d.getElementById('simMaxDistance');if(radiusInput){radiusInput.max='100';radiusInput.setAttribute('aria-description','Rayon maximal : 100 km');}
    d.documentElement.dataset.tccVersion='v9';
    d.title='Tesla Charge Companion';
    const heading=d.querySelector('header h1,h1');
    if(heading)heading.textContent='⚡ Tesla Charge Companion';
    const syncBadge=d.querySelector('header #globalSyncBadge');
    if(syncBadge){const line=syncBadge.closest('p')||syncBadge;line.style.display='none';}
    for(const line of d.querySelectorAll('header > p')){
      if(/^Version\s|^Compar(?:ateur|aison)/i.test(text(line.textContent)))line.style.display='none';
    }
    const hideLegacyNlBlocks=()=>{
      const refreshButtons=[...d.querySelectorAll('button')].filter(btn=>/recharger les données|recharger.*pays[-\s]?bas/i.test(text(btn.textContent)));
      refreshButtons.forEach(btn=>{
        const obsoleteCard=btn.closest('.card');
        if(obsoleteCard&&obsoleteCard!==d.querySelector('#compare > .card'))obsoleteCard.remove();
        else btn.remove();
      });
      [...d.querySelectorAll('.small,p,small')].filter(el=>/snapshot DOT[-\s]?NL|données Pays[-\s]?Bas|données des Pays[-\s]?Bas/i.test(text(el.textContent))).forEach(el=>{
        const obsoleteCard=el.closest('.card');
        if(obsoleteCard&&obsoleteCard!==d.querySelector('#compare > .card'))obsoleteCard.remove();
        else el.remove();
      });
    };
    hideLegacyNlBlocks();
    if(typeof w.MutationObserver==='function'){
      const observer=new w.MutationObserver(hideLegacyNlBlocks);
      observer.observe(d.body,{childList:true,subtree:true});
    }
    const legacyTabs=[...d.querySelectorAll('button')].filter(btn=>/^(Bornes|Ajouter \/ modifier|Devises|Synchronisation)$/i.test(text(btn.textContent)));
    legacyTabs.forEach(btn=>{btn.hidden=true;btn.style.display='none';});
  }
  function installUsageHelpTab(w){
    const d=w.document,nav=d.querySelector('header nav'),main=d.querySelector('main');
    if(!nav||!main||d.getElementById('v9UsageHelpTab'))return;
    const button=d.createElement('button');button.id='v9UsageHelpTab';button.type='button';button.textContent='Mode d’emploi';
    button.setAttribute('aria-controls','v9UsageHelp');button.setAttribute('aria-label','Ouvrir le mode d’emploi');
    const panel=d.createElement('section');panel.id='v9UsageHelp';panel.className='panel';
    panel.innerHTML='<div class="card"><h2>Mode d’emploi</h2>'+
      '<h3>1. Préparer la recherche</h3><p>Saisis une adresse de départ, une ville ou un code postal, ou touche le bouton de localisation : l’adresse trouvée s’affiche, la recherche part de ta position exacte. Choisis le rayon, puis règle la batterie et l’objectif avec les nombres ou le curseur. L’horaire, la météo et le profil de calcul sont dans « Horaires et conditions ». Dans la préproduction, tu peux aussi modifier la capacité utile, la consommation et les puissances maximales AC/DC du véhicule. Les valeurs affichées au départ sont un profil indicatif, pas des caractéristiques confirmées de ton véhicule. Un code postal seul est cherché uniquement dans les '+postalScope()+' ; s’il existe dans plusieurs d’entre eux, TCC te demande lequel. Ailleurs, ajoute la ville ou le pays.</p>'+
      '<h3>2. Choisir les réseaux</h3><p>Tous les réseaux sont sélectionnés au départ. « Tesla » limite la recherche au réseau Tesla. « Choisir » permet de rechercher puis de cocher les réseaux à inclure. « Tous » efface cette sélection.</p>'+
      '<h3>3. Régler les filtres et lancer le calcul</h3><p>Choisis le type AC/DC, la puissance minimale et maximale, la distance et la priorité de classement : « Prix uniquement » et « Distance uniquement » ne regardent que ce critère. Appuie sur « Simuler » pour afficher les résultats.</p>'+
      '<h3>4. Lire les prix</h3><p>Chaque PDC présente les voies Direct, Electra et Electroverse, ainsi que les abonnements sélectionnés lorsqu’ils s’appliquent. « Prix non disponible » signifie qu’aucune offre tarifaire exploitable n’est identifiée dans cette catégorie; « Tarif incalculable » signale une offre identifiée sans calcul fiable; « hors frais après charge » donne le prix de la recharge seule quand l’opérateur facture le temps branché ensuite sans publier son montant, et ce prix n’entre pas dans le classement. Le tarif calculable le plus bas est mis en évidence. Déplie « Détail du tarif » pour consulter la grille complète et la source.</p>'+
      '<h3>5. Comprendre une fiche</h3><p>Chaque station occupe une fiche unique regroupant toutes ses puissances AC/DC et leurs PDC. Déplie une puissance, puis un PDC, pour consulter les tarifs qui lui correspondent et leurs conditions. Le coût par kilomètre récupéré aide au classement; le routage détaillé se lance à la demande. « Distance estimée » : le trajet routier exact n’est demandé que pour 80 stations par recherche ; pour les autres, TCC l’estime d’après les trajets connus autour. Les horaires d’ouverture sont ceux déclarés par l’opérateur : une station fermée à ton heure d’arrivée passe après les stations ouvertes, et la fiche prévient si elle ferme avant la fin de la charge. « Horaires non précisés » : rien de clair n’est déclaré. Ces horaires peuvent changer un jour férié.</p>'+
      '<h3>6. Fraîcheur des données</h3><p>En bas de page, consulte la date d’extraction et les limites signalées pour les sources de la version utilisée.</p>'+
      '<p class="small">Les états de disponibilité en temps réel ne sont pas utilisés. Les tarifs non validés ou non comparables restent signalés comme indisponibles.</p></div>';
    main.appendChild(panel);
    button.addEventListener('click',()=>{
      d.querySelectorAll('nav button,.panel').forEach(el=>el.classList.remove('active'));
      button.classList.add('active');panel.classList.add('active');
    });
    nav.querySelectorAll('button').forEach(tab=>tab.addEventListener('click',()=>{
      if(tab===button)return;
      button.classList.remove('active');panel.classList.remove('active');
      const targetId=tab.getAttribute('data-tab');
      const targetNode=targetId?d.getElementById(targetId):null;
      const target=targetNode?.classList.contains('panel')?targetNode:
        targetNode?.closest('.panel')||targetNode?.querySelector('.panel');
      if(target)d.querySelectorAll('.panel').forEach(item=>item.classList.toggle('active',item===target));
    }));
    nav.appendChild(button);
  }

  function installPreviewValidation(w,cfg){
    if(cfg?.preproductionIsolated!==true)return;
    const d=w.document,nav=d.querySelector('header nav'),main=d.querySelector('main');
    if(!nav||!main||d.getElementById('v9ValidationTab'))return;
    const tab=d.createElement('button');tab.id='v9ValidationTab';tab.type='button';tab.textContent='Tester TCC V9';
    tab.setAttribute('aria-controls','v9ValidationPanel');
    const panel=d.createElement('section');panel.id='v9ValidationPanel';panel.className='panel';
    panel.innerHTML='<div class="card"><h2>Parcours de validation TCC V9</h2>'+
      '<ol><li>Recherche une station ou utilise ta position, puis ouvre sa fiche sur la carte.</li>'+
      '<li>Vérifie les EVSE, les prises et les puissances AC/DC regroupées.</li>'+
      '<li>Compare Direct, Electra et Electroverse. « Tarif incalculable » indique une offre sans calcul fiable ; « plusieurs prix publiés », des montants dont la source ne dit pas lequel s’applique, hors classement ; « hors frais après charge » ou « hors frais à la minute », le prix de la recharge seule quand la règle de ces frais n’est pas publiée.</li>'+
      '<li>Règle batterie, objectif, consommation et puissance du véhicule ; vérifie coût, durée et coût/km lorsqu’ils sont calculables.</li>'+
      '<li>Essaie les filtres, abonnements et la vue mobile.</li></ol>'+
      '<label for="v9FeedbackText">Une anomalie ? Décris la station, le tarif ou le calcul observé.</label>'+
      '<textarea id="v9FeedbackText" rows="4" style="width:100%;box-sizing:border-box;margin-top:8px" placeholder="Décris ce qui ne correspond pas à tes attentes"></textarea>'+
      '<button id="v9FeedbackShare" type="button" class="primary" style="margin-top:8px">Partager ce signalement</button>'+
      '<p id="v9FeedbackStatus" class="small" role="status" aria-live="polite"></p></div>';
    main.appendChild(panel);nav.appendChild(tab);
    tab.addEventListener('click',()=>{d.querySelectorAll('nav button,.panel').forEach(el=>el.classList.remove('active'));tab.classList.add('active');panel.classList.add('active');});
    nav.querySelectorAll('button').forEach(other=>{if(other!==tab)other.addEventListener('click',()=>{tab.classList.remove('active');panel.classList.remove('active');});});
    panel.querySelector('#v9FeedbackShare').addEventListener('click',async()=>{
      const description=panel.querySelector('#v9FeedbackText').value.trim(),status=panel.querySelector('#v9FeedbackStatus');
      if(!description){status.textContent='Décris d’abord l’anomalie à signaler.';return;}
      const body='TCC V9 · signalement\nBundle : '+text(cfg.preparedBundleId)+'\nPage : '+w.location.href+'\n\n'+description;
      try{
        if(typeof w.navigator.share==='function'){
          await w.navigator.share({title:'Signalement TCC V9',text:body});status.textContent='Signalement partagé.';
        }else if(w.navigator.clipboard?.writeText){
          await w.navigator.clipboard.writeText(body);status.textContent='Signalement copié. Colle-le dans ta conversation TCC.';
        }else{status.textContent='Copie ce texte et envoie-le dans ta conversation TCC : '+body;}
      }catch(error){status.textContent=error?.name==='AbortError'?'Partage annulé.':'Partage indisponible. Copie ton message et envoie-le dans ta conversation TCC.';}
    });
  }

  function installBaseUpdatesFooter(w,cfg,publicData){
    const d=w.document;if(d.getElementById('v9BaseUpdates'))return;
    const footer=d.createElement('footer');footer.id='v9BaseUpdates';footer.className='card small';
    footer.style.cssText='max-width:720px;margin:18px auto 24px;padding:12px 16px;box-sizing:border-box';
    footer.innerHTML='<details><summary><b>Dates de mise à jour des bases TCC</b></summary><p>Chargement des dates des sources…</p></details>';
    (d.querySelector('main')||d.body).appendChild(footer);
    if(cfg?.publicDataEngine){
      publicData.then(async remote=>{
        const url=new URL('../snapshot-inputs/source-renewals.json',w.location.href).href;
        const fetchData=remote?.fetchData||w.fetch.bind(w);
        const response=await fetchData(url,{cache:'no-store'});
        if(!response.ok)throw new Error('sources '+response.status);
        const report=await response.json();
        if(!Array.isArray(report.sources))throw new Error('invalid source report');
        const rows=report.sources.filter(row=>row.disposition!=='disabled').map(row=>{
          const date=new Date(row.served?.sourceRetrievedAt||'');
          const hasDate=Number.isFinite(date.getTime());
          const fallback=row.served?.rejectedNewerArchives?.length>0;
          const notes=[];
          if(!hasDate)notes.push('Date d’extraction non attestée');
          if(row.disposition==='partial')notes.push('Extraction partielle');
          if(fallback)notes.push('Extraction précédente après un échec');
          if(row.disposition==='verified_last_good'&&!fallback)notes.push('Dernier relevé vérifié conservé');
          if(row.disposition==='unavailable')notes.push('Source indisponible');
          if(row.selection?.disposition==='no_admissible_archive')notes.push('Dernier renouvellement indisponible');
          const observed=hasDate?date.toLocaleString('fr-FR',{timeZone:'Europe/Paris'}):'—';
          return '<tr><th scope="row">'+esc(row.served?.source||row.id)+'</th><td>'+esc((row.countries||[]).join(', '))+'</td><td>'+esc(observed)+'</td><td>'+esc(notes.join(' · ')||'Vérifiée')+'</td></tr>';
        }).join('');
        const version=remote?.snapshotId||cfg.snapshotId;
        footer.querySelector('details').innerHTML='<summary><b>Dates de mise à jour des bases TCC</b></summary><p>Version '+esc(version)+(remote?'':' · données embarquées dans le site')+'</p><div style="overflow:auto"><table><thead><tr><th>Source</th><th>Pays</th><th>Extraction (heure de Paris)</th><th>État</th></tr></thead><tbody>'+rows+'</tbody></table></div>';
      }).catch(()=>{footer.querySelector('details').innerHTML='<summary><b>Dates de mise à jour des bases TCC</b></summary><p>Le relevé des dates de la version utilisée est indisponible.</p>';});
      return;
    }
    const base=String(cfg?.runtimeBase||'runtime');
    w.fetch(base+'/data/v9/base-dates.json',{cache:'no-store'}).then(response=>{if(!response.ok)throw new Error('dates '+response.status);return response.json();}).then(data=>{
      const rows=(data?.bases||[]).map(item=>{
        const date=item.date?new Date(item.date+'T00:00:00').toLocaleDateString('fr-FR',{timeZone:'Europe/Paris'}):'Date non fournie';
        const note=item.dateType==='source'?'Source':'Révision épinglée';
        return'<tr><th style="text-align:left;padding:4px 10px 4px 0">'+esc(item.label||item.id)+'</th><td style="padding:4px 8px">'+esc(date)+'</td><td style="padding:4px 0;color:#9299a2">'+note+'</td></tr>';
      }).join('');
      footer.querySelector('details').innerHTML='<summary><b>Dates de mise à jour des bases TCC</b></summary><p>Dates source si disponibles; sinon date de révision épinglée du snapshot.</p><div style="overflow:auto"><table><tbody>'+rows+'</tbody></table></div><p class="small">Snapshot '+esc(data.snapshotId||'V9')+' · données figées pour les tests.</p>';
    }).catch(()=>{footer.querySelector('details').innerHTML='<summary><b>Dates de mise à jour des bases TCC</b></summary><p>Le relevé des dates est indisponible dans cette version du snapshot.</p>';});
  }
  // What this page runs against what is published now. Browser caches never answer here.
  async function publishedVersion(w){
    const read=async url=>{
      const response=await w.fetch(url,{cache:'no-store',signal:w.AbortSignal?.timeout?.(8000)});
      if(!response.ok)throw new Error('version '+response.status);
      return{value:await response.json(),date:response.headers?.get?.('last-modified')||null};
    };
    const [page,data]=await Promise.all([
      read(new URL('v9-production-shell/shell-config.json',w.document.baseURI).href),
      read('https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/v9-public-data/current.json')]);
    return{engine:text(page.value.publicDataEngine),snapshotId:text(page.value.snapshotId),pageDate:page.date,revision:text(data.value.revision)};
  }
  function versionState(cfg,remote,published){
    if(published.engine!==text(cfg?.publicDataEngine)||published.snapshotId!==text(cfg?.snapshotId))return'page';
    if(!remote)return'embedded';
    return remote.revision&&published.revision!==remote.revision?'data':'current';
  }
  const versionTexts={
    page:'Une nouvelle version de TCC est en ligne.',
    data:'Des prix plus récents sont en ligne.',
    embedded:'Les derniers prix n’ont pas pu être chargés : TCC utilise ceux enregistrés dans la page.'
  };
  const ownScripts=w=>[...w.document.querySelectorAll('script[src]')].map(script=>script.src).filter(src=>new URL(src).origin===w.location.origin);
  // Every file of the page is asked again from the site before reloading.
  async function reloadPublished(w){
    await Promise.race([Promise.allSettled([w.location.href,...ownScripts(w)].map(url=>w.fetch(url,{cache:'reload'}))),
      new Promise(resolve=>w.setTimeout(resolve,8000))]);
    w.location.reload();
  }
  // After a new release, are the engine files in use really the released ones?
  async function staleScripts(w){
    const read=async(src,cache)=>{const response=await w.fetch(src,{cache});return response.ok?response.text():null;};
    const pairs=await Promise.all(ownScripts(w).map(async src=>{const used=await read(src,'force-cache');return[used,await read(src,'reload')];}));
    return pairs.some(([used,fresh])=>used!=null&&fresh!=null&&used!==fresh);
  }
  function installVersionWatch(w,cfg,publicData){
    const d=w.document;
    if(!cfg?.publicDataEngine||cfg.preproductionCandidateBase||d.getElementById('v9Version'))return null;
    const line=d.createElement('p');line.id='v9Version';line.className='small';line.style.margin='0 0 8px';line.textContent='Vérification de la version…';
    d.getElementById('v9BaseUpdates')?.prepend(line);
    const banner=d.createElement('div');banner.id='v9VersionBanner';banner.setAttribute('role','status');banner.hidden=true;
    banner.style.cssText='position:sticky;top:0;z-index:1200;padding:10px 14px;background:#f4a64a;color:#111;text-align:center;font-weight:600';
    const label=d.createElement('span'),button=d.createElement('button');
    button.type='button';button.textContent='Actualiser';button.style.cssText='width:auto;margin:0 0 0 10px;padding:8px 14px;border:0;border-radius:8px;background:#111;color:#fff;font:inherit;cursor:pointer';
    button.addEventListener('click',()=>{button.disabled=true;button.textContent='Actualisation…';reloadPublished(w);});
    banner.append(label,button);d.body.prepend(banner);
    let last=0,pending=null;
    // Nothing typed and no search on screen: reloading loses nothing.
    const idle=()=>!d.querySelector('#results .v9-result-card')&&!text(d.getElementById('simOrigin')?.value);
    const day=value=>{const date=new Date(value||'');return Number.isFinite(date.getTime())?date.toLocaleString('fr-FR',{timeZone:'Europe/Paris',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}):null;};
    async function check(){
      if(pending)return pending;
      if(Date.now()-last<60000)return null;
      last=Date.now();
      pending=(async()=>{
        const remote=await publicData.catch(()=>null);
        const published=await publishedVersion(w),state=versionState(cfg,remote,published),date=day(published.pageDate);
        if(state==='current'){
          banner.hidden=true;
          line.textContent='✓ TCC est à jour'+(date?' · page publiée le '+date:'')+' · vérifié à '+new Date().toLocaleTimeString('fr-FR',{timeZone:'Europe/Paris',hour:'2-digit',minute:'2-digit'});
          return state;
        }
        line.textContent=label.textContent=versionTexts[state];
        const attempt=published.engine+'|'+published.snapshotId+'|'+published.revision;
        let tried=true;try{tried=w.sessionStorage.getItem('tccV9Reloaded')===attempt;if(!tried&&state==='page'&&idle())w.sessionStorage.setItem('tccV9Reloaded',attempt);}catch(_){}
        // One automatic reload per version: never a loop when the site is slow to change.
        if(state==='page'&&!tried&&idle())await reloadPublished(w);else banner.hidden=false;
        return state;
      })().catch(()=>{line.textContent='Version non vérifiée : connexion indisponible.';return null;}).finally(()=>{pending=null;});
      return pending;
    }
    (async()=>{
      let known=null;const key='tccV9Engine';
      try{known=w.localStorage.getItem(key);w.localStorage.setItem(key,cfg.publicDataEngine);}catch(_){}
      if(known&&known!==cfg.publicDataEngine&&await staleScripts(w).catch(()=>false)){
        if(idle())return reloadPublished(w);
        label.textContent=versionTexts.page;banner.hidden=false;return;
      }
      await check();
    })();
    d.addEventListener('visibilitychange',()=>{if(d.visibilityState==='visible')check();});
    w.addEventListener('pageshow',event=>{if(event.persisted){last=0;check();}});
    d.addEventListener('click',event=>{if(event.target?.closest?.('button'))check();},{passive:true});
    w.setInterval?.(()=>{if(d.visibilityState==='visible')check();},600000);
    return{check,line,banner};
  }
  function installV9MobileLayout(w){
    const d=w.document;
    if(d.getElementById('v9MobileLayoutStyle'))return;
    const style=d.createElement('style');
    style.id='v9MobileLayoutStyle';
    style.textContent='html,body{width:100%!important;max-width:none!important;overflow-x:hidden!important}@supports(overflow:clip){body{overflow:visible!important;overflow-x:clip!important}}body{zoom:1!important}#compare,#compare .card,#compare .grid,#results{width:100%!important;max-width:720px!important;box-sizing:border-box!important;margin-left:auto!important;margin-right:auto!important}#v9UsageHelp{max-width:720px;margin:0 auto}#v9UsageHelp .card{line-height:1.55}#v9UsageHelp h2{margin-top:0}#v9BaseUpdates{width:calc(100% - 20px)}@media(max-width:600px){body{font-size:16px!important}#compare{padding-left:10px!important;padding-right:10px!important}}';
    style.textContent+='body{box-sizing:border-box!important}.v9-result-card{min-width:0;overflow-wrap:anywhere}.v9-result-card a{color:#8ec5ff}.v9-station-links a{display:inline-block;padding:4px 0;font-size:13px}.v9-station-meta,.v9-station-meta .small{color:#9fa9b5;font-size:12px}.v9-station-meta{margin-top:4px;line-height:1.45}.v9-station-facts,.v9-station-cost{font-size:13px;line-height:1.45}.v9-station-meta>div,.v9-station-facts>div{display:inline}.v9-station-meta>div+div::before,.v9-station-facts>div+div::before{content:" · "}.v9-station-best{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:10px 0;padding:8px 10px;border-radius:8px;background:#232b34;line-height:1.35}.v9-best-amount{flex:none;max-width:55%;text-align:right}.v9-best-amount .v9-amount{font-size:1.25em;font-weight:700}.v9-best-amount .v9-amount-note{display:block}.v9-amount{white-space:nowrap}.v9-amount-note{color:#aeb8c4;font-size:.85em;font-weight:400}.v9-power-group{margin:8px 0;border:1px solid #34404c;border-radius:8px;padding:8px}.v9-power-group>summary,.v9-pdc-detail>summary{cursor:pointer}.v9-power-group>summary{font-weight:400}.v9-power-group>summary::marker,.v9-pdc-detail>summary::marker{color:#f4a64a}.v9-power-lane-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:7px}.v9-power-lane{display:flex;flex-direction:column;gap:3px;min-width:0;padding:6px 8px;border:0 solid;border-left-width:4px;border-radius:6px;background:#171e26}.v9-power-lane>b{flex:none;font-weight:500}.v9-power-lane small{font-size:15px;min-width:0}.v9-lane-best{background:#2a3541}.v9-lane-best>b,.v9-lane-best .v9-amount{font-weight:700}.v9-lane-none{opacity:.62}.v9-lane-none small{font-size:13px}.v9-power-content{padding:4px 0}.v9-pdc-detail{margin:7px 0;padding:8px;border-radius:6px;background:#171e26}.v9-pdc-detail .v9-tariffs{max-width:100%}@media(max-width:600px){.v9-power-lane-grid{grid-template-columns:1fr}.v9-power-lane-grid{gap:4px}.v9-power-lane{flex-direction:row;justify-content:space-between;align-items:center;gap:10px}.v9-power-lane small{text-align:right}.v9-pdc-detail .v9-tariff-row{grid-template-columns:minmax(0,1fr)!important}.v9-pdc-detail .v9-lane-amount{text-align:left}}';
    style.textContent+='#v9FloatingNavigation{position:fixed;right:max(12px,env(safe-area-inset-right));bottom:max(14px,env(safe-area-inset-bottom));z-index:999;display:flex;gap:8px;max-width:calc(100vw - 24px);transition:transform .2s,opacity .2s}#v9FloatingNavigation.v9-nav-away{transform:translateY(150%);opacity:0;pointer-events:none;visibility:hidden}#v9JumpFilters{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#v9SearchSummary{font-weight:400;color:#c3ccd6}#v9FloatingNavigation button{width:auto;min-width:46px;min-height:44px;padding:10px 12px;border-radius:999px;background:#202c39;color:#fff;border:1px solid #8796a8;box-shadow:0 3px 12px #0008;cursor:pointer}#v9FloatingNavigation button:focus-visible{outline:3px solid #f4a64a;outline-offset:3px}@media(max-width:600px){#v9FloatingNavigation{right:10px;bottom:max(10px,env(safe-area-inset-bottom));gap:6px}#v9FloatingNavigation button{padding:8px 14px;font-size:14px}}@media(prefers-reduced-motion:reduce){#v9FloatingNavigation *{scroll-behavior:auto}}';
    d.head.appendChild(style);
  }

  // Lot 2: accessible, compact navigation without changing form semantics.
  function installFloatingNavigation(w){
    const d=w.document;
    if(d.getElementById('v9FloatingNavigation'))return;
    const compare=d.getElementById('compare');
    if(!compare)return;
    const nav=d.createElement('nav');
    nav.id='v9FloatingNavigation';
    nav.setAttribute('aria-label','Navigation rapide TCC');
    nav.innerHTML='<button type="button" id="v9JumpFilters" aria-label="Modifier la recherche">Filtres<span id="v9SearchSummary"></span></button>'+
      '<button type="button" id="v9JumpTop" aria-label="Revenir en haut de page">↑</button>';
    d.body.appendChild(nav);
    const filters=nav.querySelector('#v9JumpFilters');
    const top=nav.querySelector('#v9JumpTop');
    filters.addEventListener('click',()=>{
      const form=d.querySelector('#compare .v9-search');
      const panel=form?null:d.querySelector('#compare .v9-filter-group');
      const target=form||panel||compare;
      if(panel)panel.open=true;
      const containingPanel=compare.closest('.panel');
      if(containingPanel&&!containingPanel.classList.contains('active')){
        const tab=[...d.querySelectorAll('header nav button')].find(button=>
          d.getElementById(button.getAttribute('data-tab'))===containingPanel);
        tab?.click();
      }
      target.scrollIntoView?.({behavior:'smooth',block:'start'});
      // No focus on a text field here: on a phone it would open the keyboard.
      panel?.querySelector('summary')?.focus?.({preventScroll:true});
    });
    top.addEventListener('click',()=>w.scrollTo?.({top:0,behavior:'smooth'}));
    // Never over the search form, and out of the way while reading down the list.
    let last=w.scrollY||0;
    const place=()=>{
      const form=d.querySelector('#compare .v9-search');if(!form||!nav.classList)return;
      const y=w.scrollY||0,card=form.closest('.card')||form,onForm=card.getBoundingClientRect().bottom>80;
      if(onForm)nav.classList.add('v9-nav-away');
      else if(Math.abs(y-last)>6)nav.classList.toggle('v9-nav-away',y>last);
      last=y;
    };
    w.addEventListener?.('scroll',place,{passive:true});place();
    d.querySelector('#compare .v9-search')?._v9Sync?.();
  }
  function installCurrentPositionButton(w){
    const input=w.document.getElementById('simOrigin');
    if(!input||w.document.getElementById('v9UseCurrentPosition'))return;
    const button=w.document.createElement('button');
    button.id='v9UseCurrentPosition';button.type='button';
    button.className='secondary';
    button.innerHTML='<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="6.5"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/><path d="M12 2v3.5M12 18.5V22M2 12h3.5M18.5 12H22"/></svg>';
    button.setAttribute('aria-label','Utiliser ma position actuelle');
    button.title='Utiliser ma position actuelle';
    const host=input.parentElement||input,note=w.document.createElement('small');
    note.id='v9OriginNote';note.setAttribute('role','status');
    host.appendChild(button);host.appendChild(note);
    const save=w.document.querySelector('button[onclick="saveDefaultOrigin()"]');
    if(save){save.id='v9SaveDefaultOrigin';save.type='button';save.title=text(save.textContent);
      save.textContent='Garder comme départ par défaut';host.appendChild(save);}
    const done=message=>{button.disabled=false;button.removeAttribute('aria-busy');note.textContent=message||'';};
    const fill=(value,coordinates)=>setOrigin(w,value,coordinates);
    button.addEventListener('click',()=>{
      if(!w.navigator?.geolocation){done('Position indisponible sur cet appareil.');return;}
      button.disabled=true;button.setAttribute('aria-busy','true');note.textContent='Localisation en cours…';
      w.navigator.geolocation.getCurrentPosition(
        async position=>{
          const lat=Number(position.coords.latitude).toFixed(6),lon=Number(position.coords.longitude).toFixed(6),coordinates=lat+', '+lon;
          fill(coordinates,null);
          let label=null;
          try{
            const control=typeof w.AbortController==='function'?new w.AbortController():null,timer=control&&w.setTimeout(()=>control.abort(),6000);
            const response=await w.fetch(reverseAddressUrl(lat,lon),{headers:{Accept:'application/json'},...(control?{signal:control.signal}:{})});
            if(timer)w.clearTimeout(timer);
            const address=response.ok?(await response.json())?.address:null,code=text(address?.country_code).toUpperCase();
            if(/^[A-Z]{2}$/.test(code))try{w.sessionStorage.setItem(countryCacheKey({lat,lon}),code);}catch(_){}
            label=address?addressLabel(address):null;
            // Local storage must hold the exact position, or the shown address would be searched instead of it.
            if(label&&input.value===coordinates){fill(label,coordinates);if(gpsOrigin(w,label)!==coordinates){fill(coordinates,null);label=null;}}
          }catch(_){label=null;}
          done(label?'Recherche depuis ta position exacte.':'Adresse introuvable : recherche depuis tes coordonnées.');
        },
        error=>{
          done(error?.code===1?'Autorise la localisation dans ton navigateur, puis réessaie.':'Position introuvable. Réessaie ou saisis une adresse.');
          diagnosticStore(w,{mode:'candidate',outcome:'geolocation-error',reason:error?.message||'permission-or-unavailable'});
        },
        {enableHighAccuracy:true,maximumAge:120000,timeout:10000}
      );
    });
    input.addEventListener('input',()=>{if(!button.disabled)note.textContent=postalCode(input.value)?'Un code postal seul est cherché dans les '+postalScope()+'.':'';});
  }

  function mountCheckboxDropdown(w,select,detailsId,{title,allValue=null}={}){
    if(!select)return null;
    select.multiple=true;
    select.style.display='block';
    select.setAttribute('aria-label',title||'Sélection multiple');
    select.style.width='100%';
    select.style.minHeight='96px';
    let details=w.document.getElementById(detailsId);
    if(!details){
      details=w.document.createElement('details');
      details.id=detailsId;
      details.className='v9-select-dropdown';
      select.parentNode?.insertBefore(details,select);
    }
    details.innerHTML='<summary><b>'+esc(title||'Sélection')+'</b><span class="v9-dropdown-value"></span></summary>';details.style.flex='1 1 auto';
    details.appendChild(select);
    const summary=details.querySelector('.v9-dropdown-value');
    const redraw=()=>{
      const options=[...select.options],selected=[...select.selectedOptions];
      const labels=selected.map(o=>text(o.textContent));
      if(summary)summary.textContent=allValue&&selected.some(o=>text(o.value)===allValue)?'Tous les réseaux':(select.dataset.v9Mode==='all'?'Tous les réseaux':select.dataset.v9Mode==='tesla'?'Tesla uniquement':(labels.length?labels.join(', '):'Aucun'));
    };
    if(!select.dataset.v9DropdownBound){
      select.dataset.v9DropdownBound='true';
      select.addEventListener('change',()=>{
        if(allValue){
          const all=[...select.options].find(o=>text(o.value)===allValue);
          const picked=[...select.selectedOptions];
          if(all&&picked.some(o=>o===all)&&picked.length>1){
            [...select.options].forEach(o=>{o.selected=o===all;});
          }else if(all&&picked.some(o=>o!==all)){
            all.selected=false;
          }
        }
        redraw();
      });
    }
    select._v9Redraw=redraw;
    redraw();
    return details;
  }

  function mountOperatorPicker(w,select){
    let panel=w.document.getElementById('v9OperatorDropdown');
    if(!panel){panel=w.document.createElement('details');panel.id='v9OperatorDropdown';}
    if(panel.dataset.v9Picker==='true'&&panel._v9Select===select)return panel;
    panel.dataset.v9Picker='true';panel._v9Select=select;
    panel.innerHTML='<summary>Choisir</summary><div class="v9-operator-body"><label class="v9-operator-search">Rechercher un réseau<input type="search" autocomplete="off" placeholder="Ex. Electra"></label><div class="v9-operator-choices" role="group" aria-label="Choix des réseaux"></div><p class="small v9-operator-empty" hidden>Aucun réseau trouvé.</p></div>';
    const choices=panel.querySelector('.v9-operator-choices'),search=panel.querySelector('input[type="search"]');
    const empty=panel.querySelector('.v9-operator-empty');
    const fold=value=>text(value).normalize('NFD').replace(/\p{M}/gu,'').toLowerCase();
    const filter=()=>{
      const query=fold(search.value.trim());let count=0;
      for(const row of choices.children){row.hidden=!fold(row.textContent).includes(query);if(!row.hidden)count++;}
      empty.hidden=count!==0;
    };
    let signature='';
    const redraw=()=>{
      const options=[...select.options].sort((a,b)=>a.textContent.localeCompare(b.textContent,'fr'));
      const next=JSON.stringify(options.map(option=>[option.value,option.textContent]));
      if(next!==signature){
        choices.innerHTML=options.map(option=>'<label><input type="checkbox" value="'+esc(option.value)+'"><span>'+esc(option.textContent)+'</span></label>').join('');
        signature=next;
      }
      const values=new Set([...select.selectedOptions].map(option=>text(option.value)));
      for(const box of choices.querySelectorAll('input'))box.checked=values.has(text(box.value));
      filter();
    };
    search.addEventListener('input',filter);
    choices.addEventListener('change',()=>{
      const values=new Set([...choices.querySelectorAll('input:checked')].map(input=>text(input.value)));
      for(const option of select.options)option.selected=values.has(text(option.value));
      select.dispatchEvent(new w.Event('change',{bubbles:true}));
    });
    select._v9Redraw=redraw;redraw();return panel;
  }

  function installOperatorMultiSelect(w){
    const select=w.document.getElementById('simOperatorFilter');
    if(!select)return;
    const field=select.closest('.full')||select.parentElement;
    field?.querySelector(':scope > label')?.remove();
    select.parentElement?.querySelector(':scope > label')?.remove();
    const previousValues=select.multiple?[...select.selectedOptions].map(option=>text(option.value)).filter(Boolean):[];
    const options=new Map();
    for(const option of [...select.options]){
      const value=text(option.value),label=text(option.textContent);
      if(!value||value==='all')continue;
      options.set(value,value==='tesla'?'Tesla':label);
    }
    if(!options.has('tesla'))options.set('tesla','Tesla');
    select.multiple=true;select.setAttribute('multiple','');select.dataset.v9Multi='true';
    select.setAttribute('aria-label','Opérateurs à afficher');
    const remembered=w.__TCCV9OperatorSelection;
    const mode=remembered?.mode||'all';
    select.innerHTML=[...options.entries()].map(([value,label])=>'<option value="'+esc(value)+'">'+esc(label)+'</option>').join('');
    const initial=mode==='all'?[]:mode==='tesla'?['tesla']:(remembered?.values||previousValues).filter(value=>options.has(value));
    for(const option of [...select.options])option.selected=initial.includes(text(option.value));
    select.dataset.v9Mode=initial.length?(initial.length===1&&initial[0]==='tesla'?'tesla':'selected'):'all';
    let controls=w.document.getElementById('v9OperatorControls');
    if(!controls){controls=w.document.createElement('div');controls.id='v9OperatorControls';}
    const makeButton=(id,label,title)=>{
      let button=w.document.getElementById(id);
      if(!button){button=w.document.createElement('button');button.type='button';button.id=id;button.className='secondary';button.textContent=label;button.title=title;}
      return button;
    };
    const group=select.closest('.v9-network-controls'),displayLabel=group?.querySelector('.v9-network-heading');
    let active=w.document.getElementById('v9ActiveNetworkFilter');
    if(!active){active=w.document.createElement('span');active.id='v9ActiveNetworkFilter';}
    if(displayLabel){displayLabel.textContent='Réseaux';active.setAttribute('role','status');displayLabel.after(active);}
    const dropdown=mountOperatorPicker(w,select);
    const updateSummary=()=>{
      const mode=select.dataset.v9Mode||'all',count=select.selectedOptions.length;
      w.__TCCV9OperatorSelection={mode,values:[...select.selectedOptions].map(option=>text(option.value))};
      active.textContent=mode==='selected'?count+' réseau'+(count===1?' sélectionné':'x sélectionnés'):'';dropdown?.classList?.toggle('v9-picked',mode==='selected');
      all.setAttribute('aria-pressed',String(mode==='all'));tesla.setAttribute('aria-pressed',String(mode==='tesla'));
      select._v9Redraw?.();
    };
    const choose=mode=>{
      select.dataset.v9Mode=mode;
      for(const option of [...select.options])option.selected=mode==='tesla'&&text(option.value)==='tesla';
      select.dispatchEvent(new w.Event('change',{bubbles:true}));
    };
    if(!select.dataset.v9SummaryBound){
      select.addEventListener('change',()=>{
        const values=[...select.selectedOptions].map(option=>text(option.value));
        select.dataset.v9Mode=values.length?(values.length===1&&values[0]==='tesla'?'tesla':'selected'):'all';
        updateSummary();
      });
      select.dataset.v9SummaryBound='true';
    }
    const tesla=makeButton('v9TeslaOnly','Tesla','Afficher uniquement le réseau Tesla');
    const all=makeButton('v9AllNetworks','Tous','Afficher tous les réseaux');
    tesla.onclick=()=>choose('tesla');all.onclick=()=>choose('all');
    controls.append(all,tesla,dropdown);
    if(controls.parentElement!==field)field?.insertBefore(controls,field.querySelector(':scope > .v9-search-head')?.nextSibling||field.firstChild);
    select.style.cssText='display:none';
    updateSummary();
    if(w.__TCCV9OperatorSelect!==select){
      w.__TCCV9OperatorSelect=select;
      const observer=new w.MutationObserver(()=>{
        const current=w.document.getElementById('simOperatorFilter');
        if(current&&current!==w.__TCCV9OperatorSelect)installOperatorMultiSelect(w);
        else if(current&&!current.multiple){current.multiple=true;current.setAttribute('multiple','');}
      });
      observer.observe(w.document.documentElement,{subtree:true,childList:true,attributes:true,attributeFilter:['multiple']});
      w.__TCCV9OperatorObserver=observer;
    }
  }

  const OPERATOR_CATALOG_KEY='tccV9OperatorCatalogsV1';
  function operatorCatalogKey(area){
    const origin=area?.query?.origin||{};
    const filters=area?.query?.filters||{};
    const key={country:text(area?.query?.countryCode).toUpperCase(),lat:Number(origin.lat).toFixed(3),lon:Number(origin.lon).toFixed(3),radius:Number(area?.query?.radiusKm)||0,connectorKinds:(filters.connectorKinds||[]).slice().sort(),minPowerKw:num(filters.minPowerKw),maxPowerKw:num(filters.maxPowerKw)};
    return JSON.stringify(key);
  }
  function operatorRows(area){
    const operators=new Map([['tesla','Tesla']]);
    for(const operator of area?.availableOperators||area?.operators||[]){const id=text(operator?.id||'').toLowerCase(),label=text(operator?.name||'');if(id&&label&&id!=='tesla')operators.set(id,label);}
    for(const station of area?.stations||[]){
      const op=station.physicalOperator||station.operator||{};
      const id=text(op.id||station.operatorId||'').toLowerCase();
      const label=text(op.name||station.operatorName||'');
      if(id&&label&&id!=='tesla')operators.set(id,label);
    }
    return operators;
  }
  function refreshOperatorOptions(w,area){
    const select=w.document.getElementById('simOperatorFilter');if(!select)return;
    const current=select.multiple?[...select.selectedOptions].map(option=>text(option.value)).filter(Boolean):(text(select.value)?[text(select.value)]:[]);
    const mode=select.dataset.v9Mode||'all',key=operatorCatalogKey(area),cacheKey=OPERATOR_CATALOG_KEY;
    let catalogs={};try{catalogs=JSON.parse(w.sessionStorage.getItem(cacheKey)||'{}');}catch(_){}
    const incoming=operatorRows(area),operators=new Map([['tesla','Tesla']]);
    const cached=catalogs[key];
    if(cached&&Array.isArray(cached)&&mode!=='all')for(const row of cached){if(Array.isArray(row)&&row.length===2)operators.set(text(row[0]),text(row[1]));}
    for(const [id,label] of incoming)operators.set(id,label);
    catalogs[key]=[...operators.entries()];
    try{w.sessionStorage.setItem(cacheKey,JSON.stringify(catalogs));}catch(_){}
    select.innerHTML=[...operators.entries()].map(([value,label])=>'<option value="'+esc(value)+'">'+esc(label)+'</option>').join('');
    const keep=mode==='all'?[]:mode==='tesla'?['tesla']:current;
    for(const option of [...select.options])option.selected=keep.includes(text(option.value));
    select.dataset.v9Mode=keep.length?(keep.length===1&&keep[0]==='tesla'?'tesla':'selected'):'all';
    select._v9Redraw?.();
    select.dispatchEvent(new w.Event('change',{bubbles:true}));
  }

  function installPowerTypeFilter(w){
    const operator=w.document.getElementById('simOperatorFilter');if(!operator||w.document.getElementById('simPowerType'))return;
    const host=w.document.createElement('div');host.className='full';
    host.innerHTML='<div class="v9-power-filter"><div class="v9-search-head"><b>Recharge</b><span class="v9-power-hint"></span></div><div class="v9-power-row"><div class="v9-charge-types" role="group" aria-label="Type de recharge"><label><input id="simPowerAc" type="checkbox"> AC</label><label><input id="simPowerDc" type="checkbox"> DC</label></div><div class="v9-power-range"><label>Min.<input id="simMinPowerKw" type="number" min="1" step="1" inputmode="numeric" placeholder="Min kW" aria-label="Puissance minimale en kW"></label><label>Max.<input id="simMaxPowerKw" type="number" min="1" step="1" inputmode="numeric" placeholder="Max kW" aria-label="Puissance maximale en kW"></label></div></div><select id="simPowerType" multiple aria-hidden="true" tabindex="-1" style="display:none"><option value="AC">AC</option><option value="DC">DC</option></select></div>';
    const parent=operator.closest('label')||operator.parentElement;parent?.parentElement?.insertBefore(host,parent.nextSibling);
    const select=host.querySelector('#simPowerType'),ac=host.querySelector('#simPowerAc'),dc=host.querySelector('#simPowerDc');
    const sync=()=>{for(const option of [...select.options])option.selected=option.value==='AC'?ac.checked:dc.checked;select.dispatchEvent(new w.Event('change',{bubbles:true}));};
    ac.addEventListener('change',sync);dc.addEventListener('change',sync);
  }

  function installRankingOption(w,cfg={}){
    const select=w.document.getElementById('simRanking');if(!select)return;
    // The older page announced a 70/30 mix; these two sort on one value only.
    const single={distance:'Distance uniquement',price:'Prix uniquement'};
    for(const option of select.options)if(single[option.value])option.textContent=single[option.value];
    for(const [value,label] of [['costPerKm','Coût au km récupéré'],['totalTime','Temps total trajet + charge']]){
      if([...select.options].some(option=>option.value===value))continue;
      const option=w.document.createElement('option');option.value=value;option.textContent=label;select.appendChild(option);
    }
    // Set first launch and native form reset; later user choices are read as-is.
    // In shadow mode the shared UI must not change the legacy default.
    if(cfg.mode==='candidate'){
      for(const option of select.options)option.defaultSelected=option.value===DEFAULT_RANKING_MODE;
      select.value=DEFAULT_RANKING_MODE;
    }
  }

  const SEARCH_CSS=`
    #compare .grid.v9-search{display:grid;grid-template-columns:minmax(0,1fr);gap:22px;color:#eef1f5;color-scheme:dark}
    .v9-search *{box-sizing:border-box}
    .v9-search>*{grid-column:auto!important;min-width:0;margin:0!important}
    .v9-search label,.v9-search small,.v9-search .small{color:#a4adb8;font-size:13px;line-height:1.35}
    .v9-search label{display:block;margin:0 0 6px;font-weight:500}
    .v9-search input:not([type=checkbox]):not([type=range]),.v9-search select{width:100%!important;max-width:none!important;min-width:0!important;height:48px!important;min-height:0!important;margin:0;padding:0 12px!important;border:1px solid #353c46;border-radius:12px;background:#0d0f12;color:#fff;font-size:16px!important}
    .v9-search input[type=number]{-webkit-appearance:none;appearance:textfield;text-align:center}
    .v9-search input[type=number]::-webkit-inner-spin-button{display:none}
    .v9-search input[type=checkbox]{width:18px;height:18px;margin:0;accent-color:#f4a64a}
    .v9-search :is(button,summary,input,select),#compare .v9-run,#compare .v9-run-again{font-family:inherit!important}.v9-search :is(button,summary){cursor:pointer}
    .v9-search :is(input,select,button,summary):focus-visible,#compare .v9-run:focus-visible{outline:3px solid #f4a64a;outline-offset:2px}
    .v9-search-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:8px}
    .v9-search-head b{font-size:16px;font-weight:600;color:#fff}
    .v9-search-head>span,.v9-summary-value{color:#a4adb8;font-size:13px;font-weight:400;text-align:right;min-width:0}
    .v9-search-location{display:grid;gap:14px}
    .v9-origin{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 8px;align-items:center}
    .v9-origin>*{grid-column:1/-1}
    .v9-origin>#simOrigin{grid-column:1;grid-row:2;text-overflow:ellipsis}
    .v9-origin>#v9UseCurrentPosition{grid-column:2;grid-row:2;display:grid;place-items:center;width:48px;height:48px;margin:0;padding:0;border:1px solid #353c46;border-radius:12px;background:#0d0f12;color:#f4a64a}
    #v9UseCurrentPosition[aria-busy=true] svg{animation:v9-turn 1s linear infinite}
    #v9OriginNote{display:block;margin-top:6px}#v9OriginNote:empty{display:none}.v9-origin-choices{display:grid;gap:8px;margin-top:8px}.v9-origin-choices button{width:100%;min-height:44px;text-align:left}
    .v9-search #v9SaveDefaultOrigin{justify-self:start;width:auto;margin:2px 0 0;padding:8px 0;border:0;background:none;color:#8ec5ff;font-size:13px;font-weight:500;text-align:left}
    .v9-radius{display:grid;grid-template-columns:minmax(0,1fr) 84px;gap:0 8px;align-items:center}
    .v9-radius>*{grid-column:1/-1}.v9-radius>.small,.v9-radius>small{display:none}
    .v9-radius>#simMaxDistance{grid-column:2;grid-row:2;text-align:center}
    .v9-radius>.v9-segments{grid-column:1;grid-row:2}
    .v9-segments{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:0;border:1px solid #353c46;border-radius:12px;background:#0d0f12;overflow:hidden}
    .v9-segments>button{width:auto;height:46px;margin:0;padding:0 2px;border:0;border-radius:0;background:none;color:#d5dbe2;font-size:15px;font-weight:500}
    .v9-segments>button+button{border-left:1px solid #262c34}
    .v9-search .v9-segments>button[aria-pressed=true],.v9-search #v9OperatorControls>button[aria-pressed=true],.v9-charge-types label:has(input:checked),#v9OperatorControls>#v9OperatorDropdown.v9-picked>summary{background:#f4a64a;color:#17120a;font-weight:650}
    .v9-battery-levels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
    .v9-battery-levels>div>input{text-align:center;font-size:20px!important;font-weight:600}
    .v9-battery-slider{position:relative;height:44px;margin-top:6px}
    .v9-battery-slider::before{content:"";position:absolute;inset:18px 0;border-radius:4px;--from:calc(14px + (100% - 28px)*var(--a)/100);--to:calc(14px + (100% - 28px)*var(--b)/100);background:linear-gradient(90deg,#2b323b var(--from),#f4a64a var(--from) var(--to),#2b323b var(--to))}
    .v9-battery-slider input{position:absolute;inset:0;width:100%;height:44px;margin:0;padding:0!important;border:0!important;background:none!important;pointer-events:none;-webkit-appearance:none;appearance:none}
    .v9-battery-slider input::-webkit-slider-runnable-track{height:44px;background:none}
    .v9-battery-slider input::-moz-range-track{height:44px;background:none}
    .v9-battery-slider input::-webkit-slider-thumb{-webkit-appearance:none;box-sizing:border-box;pointer-events:auto;width:28px;height:28px;margin-top:8px;border:3px solid #f4a64a;border-radius:50%;background:#fff;box-shadow:0 1px 5px #0009;cursor:grab}
    .v9-battery-slider input::-moz-range-thumb{box-sizing:border-box;pointer-events:auto;width:28px;height:28px;border:3px solid #f4a64a;border-radius:50%;background:#fff;cursor:grab}
    .v9-inline-filters{display:grid;grid-template-columns:minmax(0,1fr);gap:22px}
    .v9-power-row{display:flex;gap:10px}
    .v9-charge-types{display:flex;flex:none;border:1px solid #353c46;border-radius:12px;background:#0d0f12;overflow:hidden}
    .v9-search .v9-charge-types label{position:relative;display:grid;place-items:center;width:56px;height:46px;margin:0;color:#d5dbe2;font-size:15px;cursor:pointer}
    .v9-search .v9-charge-types label:has(input:checked){color:#17120a}
    .v9-search .v9-charge-types label+label{border-left:1px solid #262c34}
    .v9-search .v9-charge-types input{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}
    .v9-charge-types label:has(input:focus-visible){outline:3px solid #f4a64a;outline-offset:-3px}
    .v9-power-range{display:grid;flex:1;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;min-width:0}
    .v9-search .v9-power-range label{margin:0;font-size:0}
    .v9-search .v9-power-range input{padding:0 6px!important;text-align:center}
    .v9-search ::placeholder{color:#8a94a0;opacity:1}.v9-power-range ::placeholder{font-size:14px}
    #v9OperatorControls{display:grid!important;grid-template-columns:repeat(3,minmax(0,1fr))!important;align-items:start!important;gap:8px;margin:0}
    #v9OperatorControls>button,#v9OperatorDropdown>summary{width:100%;height:46px;margin:0;padding:0 8px;border:1px solid #353c46;border-radius:12px;background:#0d0f12;color:#d5dbe2;font-size:15px;font-weight:500;text-align:center}
    #v9OperatorDropdown{min-width:0;margin:0;border:0}
    #v9OperatorDropdown>summary{display:grid;place-items:center;list-style:none}
    #v9OperatorDropdown>summary::-webkit-details-marker{display:none}
    .v9-operator-body{width:calc(300% + 16px);margin:8px 0 0 calc(-200% - 16px);padding:12px;border:1px solid #353c46;border-radius:12px;background:#0d0f12}
    .v9-operator-choices{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(140px,100%),1fr));gap:0 10px;max-height:260px;margin-top:8px;overflow:auto}
    .v9-search .v9-operator-choices label{display:flex;align-items:center;gap:8px;min-height:44px;margin:0;color:#eef1f5;font-size:15px;cursor:pointer}
    .v9-operator-choices input{flex:none}
    .v9-search .v9-operator-choices label[hidden],.v9-operator-empty[hidden]{display:none}
    .v9-operator-choices span{overflow-wrap:anywhere;min-width:0}
    #compare .v9-search .v9-filter-group{padding:0;border:0;border-top:1px solid #2b323b;border-bottom:1px solid #2b323b;border-radius:0;background:none}
    .v9-search .v9-filter-group>summary,.v9-search-box summary{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:50px;list-style:none;font-size:16px;font-weight:600;color:#fff}
    .v9-search .v9-filter-group>summary::-webkit-details-marker,.v9-search-box summary::-webkit-details-marker{display:none}
    .v9-search-box b{font-weight:600}.v9-summary-value{flex:0 1 auto;margin-left:auto}
    .v9-search .v9-filter-group>summary::after,.v9-search-box summary::after{content:"";flex:none;width:8px;height:8px;margin:-4px 4px 0 0;border:solid #a4adb8;border-width:0 2px 2px 0;transform:rotate(45deg)}
    .v9-search .v9-filter-group[open]>summary::after,.v9-search-box details[open]>summary::after{margin-top:4px;transform:rotate(225deg)}
    #compare .v9-search .v9-filter-group>.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:14px 12px;padding:4px 0 16px}
    .v9-search .v9-filter-group>.grid>*{grid-column:auto;width:auto!important;max-width:none!important;min-width:0;margin:0!important}
    .v9-search .v9-filter-group>.grid>.v9-wide{grid-column:1/-1}
    .v9-search .v9-filter-group input:is([type=date],[type=time]){-webkit-appearance:none;appearance:none;text-align:center;line-height:46px}
    .v9-search .v9-congestion-choice{display:flex;align-items:center;gap:10px;min-height:44px;color:#eef1f5;font-size:15px;cursor:pointer}
    .v9-search-box{margin:0 0 16px;border-bottom:1px solid #2b323b;padding:0 0 4px}
    header{z-index:30}
    #compare .v9-run{position:sticky;bottom:max(12px,env(safe-area-inset-bottom));z-index:20;display:block;width:100%;min-height:54px;margin:20px 0 0;border:0;border-radius:14px;background:#f4a64a;color:#17120a;font-size:18px;font-weight:700;box-shadow:0 6px 20px #000a;cursor:pointer}
    #compare .v9-run[aria-busy=true]{background:#f4a64a linear-gradient(90deg,transparent,#fff7,transparent) 0 0/40% 100% no-repeat;animation:v9-run 1.1s ease-in-out infinite}
    #compare #routeButton.v9-run-again{display:block;width:100%;margin:8px 0 0;padding:12px;border:0;background:none;color:#8ec5ff;font-size:14px;font-weight:500}
    @keyframes v9-run{from{background-position:-70% 0}to{background-position:170% 0}}
    @keyframes v9-turn{to{transform:rotate(1turn)}}
    @media(min-width:640px){#compare .grid.v9-search{grid-template-columns:repeat(2,minmax(0,1fr));gap:24px 28px}.v9-search>:is(.v9-search-location,.v9-filter-group){grid-column:1/-1!important}.v9-search-location{grid-template-columns:repeat(2,minmax(0,1fr));gap:28px;align-items:start}}
    @media(max-width:350px){.v9-search .v9-charge-types label{width:46px}.v9-search .v9-power-range input{padding:0!important}.v9-power-range ::placeholder{font-size:13px}.v9-segments>button{font-size:14px}}
    @media(prefers-reduced-motion:reduce){#compare .v9-run[aria-busy=true],#v9UseCurrentPosition[aria-busy=true] svg{animation:none}}
  `;
  function installProgressiveSearchForm(w){
    const d=w.document,grid=d.querySelector('#compare .card .grid'),known={};
    if(!grid||grid.dataset.v9Progressive==='true')return;
    const get=id=>d.getElementById(id)||known[id]||null,field=id=>get(id)?.parentElement||null;
    const make=(tag,className,html='')=>{const el=d.createElement(tag);el.className=className;el.innerHTML=html;return el;};
    const origin=field('simOrigin');if(!origin)return;
    const radius=field('simMaxDistance');
    const css=d.createElement('style');css.id='v9SearchControlsStyle';css.textContent=SEARCH_CSS;d.head.appendChild(css);
    const rename=(id,label)=>{const el=field(id)?.querySelector('label');if(el&&!el.querySelector('input,select'))el.textContent=label;};
    for(const [id,label] of [['simOrigin','Départ'],['simMaxDistance','Rayon (km)'],['simNow','Maintenant (%)'],['simTarget','Objectif (%)'],
      ['simDate','Date'],['simTime','Arrivée à la borne'],['simUnplugTime','Débranchement (facultatif)'],['simRanking','Classer par']])rename(id,label);
    const fields=Object.fromEntries(['simNow','simTarget','simDate','simTime','simUnplugTime','simCondition','simProfile','simOperatorFilter','simRanking','simPowerType'].map(id=>[id,field(id)]));
    const vehicle=[];
    if(w.__TCC_V9_SHELL_CONFIG__?.preproductionIsolated===true){
      for(const [id,label,value,min,max,step] of [
        ['v9BatteryCapacity','Capacité utile de batterie (kWh)',75,10,250,1],
        ['v9Consumption','Consommation (kWh/100 km)',15,5,60,0.1],
        ['v9MaxAc','Puissance AC maximale du véhicule (kW)',11,1,43,1],
        ['v9MaxDc','Puissance DC maximale du véhicule (kW)',250,1,500,1]]){
        const wrapper=d.createElement('label');wrapper.textContent=label;
        const input=d.createElement('input');input.id=id;input.type='number';input.min=String(min);input.max=String(max);input.step=String(step);input.value=String(value);input.required=true;
        wrapper.appendChild(input);vehicle.push(wrapper);
      }
    }
    for(const node of [origin,radius,...Object.values(fields)])if(node){node.classList.remove('full');node.removeAttribute('style');}
    const routes=get('routeButton');
    // Taken out of the page while the panel is rebuilt, the fields stay the same elements.
    for(const el of grid.querySelectorAll('[id]'))known[el.id]=el;
    grid.innerHTML='';grid.classList.add('v9-search');

    // 1. Where: the address, the GPS button in the same line, then the radius.
    const location=make('div','v9-search-location');
    location.setAttribute('role','group');location.setAttribute('aria-label','Adresse et rayon de recherche');
    origin.classList.add('v9-origin');location.appendChild(origin);
    const address=get('simOrigin');address.placeholder='Adresse, ville ou code postal';address.setAttribute('enterkeyhint','search');
    const steps=make('div','v9-segments',[2,5,10,25,50].map(km=>'<button type="button" data-v9-km="'+km+'" aria-label="'+km+' kilomètres">'+km+'</button>').join(''));
    steps.setAttribute('role','group');steps.setAttribute('aria-label','Rayons courants');
    if(radius&&radius!==origin){radius.classList.add('v9-radius');radius.appendChild(steps);location.appendChild(radius);get('simMaxDistance').setAttribute('inputmode','decimal');}
    grid.appendChild(location);

    // 2. The battery: exact numbers, or one slider with two handles.
    const battery=make('div','v9-battery','<div class="v9-search-head"><b>Batterie</b><span></span></div><div class="v9-battery-levels"></div>'+
      '<div class="v9-battery-slider"><input type="range" min="0" max="100" step="5" data-v9-for="simNow" aria-label="Batterie maintenant"><input type="range" min="0" max="100" step="5" data-v9-for="simTarget" aria-label="Objectif de batterie"></div>');
    battery.setAttribute('role','group');battery.setAttribute('aria-label','Batterie');
    for(const id of ['simNow','simTarget'])if(fields[id]){battery.querySelector('.v9-battery-levels').appendChild(fields[id]);get(id).setAttribute('inputmode','numeric');}
    if(fields.simNow||fields.simTarget)grid.appendChild(battery);

    // 3. The chargers.
    const filters=make('div','v9-inline-filters');
    filters.setAttribute('role','group');filters.setAttribute('aria-label','Recharge et classement');
    if(fields.simPowerType)filters.appendChild(fields.simPowerType);
    if(fields.simOperatorFilter){
      const section=make('section','v9-network-controls','<div class="v9-search-head"><b class="v9-network-heading">Réseaux</b></div>');
      section.appendChild(fields.simOperatorFilter);filters.appendChild(section);
    }
    if(fields.simRanking)filters.appendChild(fields.simRanking);
    if(filters.children.length)grid.appendChild(filters);

    // 4. What rarely changes stays folded, with its current value in sight.
    const more=make('details','v9-filter-group','<summary>Horaires et conditions<span class="v9-summary-value"></span></summary>'),body=make('div','grid');
    for(const id of ['simDate','simTime','simUnplugTime','simCondition','simProfile'])if(fields[id])body.appendChild(fields[id]);
    fields.simUnplugTime?.classList.add('v9-wide');
    fields.simUnplugTime?.appendChild(make('small','','Si tu indiques cette heure, l’objectif peut rester vide : la limite sera 100 %.'));
    for(const node of vehicle)body.appendChild(node);
    body.appendChild(make('label','v9-congestion-choice v9-wide','<input id="v9GlobalCongestion" type="checkbox" checked><span>Inclure les frais de congestion dans le classement</span>'));
    more.appendChild(body);grid.appendChild(more);
    const target=get('simTarget');if(target)target.required=false;

    // 5. One main action, always within reach of the thumb.
    const run=d.querySelector('#compare .card > button[onclick="compare()"]')||d.querySelector('#compare .card button.primary');
    if(run){run.classList.add('v9-run');if(routes){run.after(routes);routes.classList.add('v9-run-again');routes.removeAttribute('style');}
      run.addEventListener('click',()=>{w.__TCCV9ShowResults=true;});}
    address.addEventListener('keydown',event=>{if(event.key==='Enter'&&run){event.preventDefault();address.blur?.();run.click();}});

    const send=(input,value)=>{input.value=String(value);for(const type of ['input','change'])input.dispatchEvent(new w.Event(type,{bubbles:true}));};
    steps.addEventListener('click',event=>{const km=event.target.closest('button')?.dataset.v9Km;if(km)send(get('simMaxDistance'),km);});
    const slider=battery.querySelector('.v9-battery-slider');
    slider.addEventListener('input',event=>{
      event.stopPropagation();
      const [low,high]=slider.querySelectorAll('input'),moved=event.target;
      if(Number(low.value)>=Number(high.value))moved.value=moved===low?Math.max(0,Number(high.value)-5):Math.min(100,Number(low.value)+5);
      send(get(moved.dataset.v9For),moved.value);
    });
    const sync=()=>{
      const now=num(get('simNow')?.value),goal=num(get('simTarget')?.value),km=num(get('simMaxDistance')?.value);
      const level=(value,fallback)=>Math.max(0,Math.min(100,value??fallback));
      for(const input of slider.querySelectorAll('input'))if(d.activeElement!==input)input.value=String(input.dataset.v9For==='simNow'?level(now,0):level(goal,100));
      slider.style.setProperty('--a',level(now,0));slider.style.setProperty('--b',level(goal,100));
      battery.querySelector('.v9-search-head span').textContent=now!=null&&(goal??100)>now?'+ '+((goal??100)-now)+' %':'';
      for(const button of steps.children)button.setAttribute('aria-pressed',String(Number(button.dataset.v9Km)===km));
      const ac=get('simPowerAc')?.checked,dc=get('simPowerDc')?.checked,min=num(get('simMinPowerKw')?.value),max=num(get('simMaxPowerKw')?.value);
      const hint=grid.querySelector('.v9-power-hint');
      if(hint)hint.textContent=(ac===dc?'AC et DC':ac?'AC seulement':'DC seulement')+(min!=null&&max!=null?' · '+min+' à '+max+' kW':min!=null?' · dès '+min+' kW':max!=null?' · jusqu’à '+max+' kW':'');
      const date=get('simDate')?.value,time=get('simTime')?.value,unplug=get('simUnplugTime')?.value,today=new Date(),
        iso=today.getFullYear()+'-'+String(today.getMonth()+1).padStart(2,'0')+'-'+String(today.getDate()).padStart(2,'0');
      more.querySelector('.v9-summary-value').textContent=[date?(date===iso?'Aujourd’hui':date.split('-').reverse().slice(0,2).join('/')):'',time?time+(unplug?' → '+unplug:''):''].filter(Boolean).join(' ');
      const summary=get('v9SearchSummary');
      if(summary)summary.textContent=(km?' · '+km+' km':'')+(now!=null?' · '+now+' → '+(goal??100)+' %':'');
    };
    for(const type of ['input','change'])grid.addEventListener(type,sync);
    clearStickyTop(w);w.addEventListener?.('resize',()=>clearStickyTop(w));
    grid._v9Sync=sync;sync();
    grid.dataset.v9Progressive='true';
  }
  // The button shows the search running; pressing it leads to its results.
  function markSearch(w,running){
    const d=w.document,run=d.querySelector?.('#compare .v9-run');
    d.querySelector?.('#compare .v9-search')?._v9Sync?.();
    if(!run)return;
    w.__TCCV9Searches=Math.max(0,(w.__TCCV9Searches||0)+(running?1:-1));
    if(w.__TCCV9Searches){run.setAttribute('aria-busy','true');return;}
    run.removeAttribute('aria-busy');
    if(!w.__TCCV9ShowResults)return;
    w.__TCCV9ShowResults=false;clearStickyTop(w);
    const list=d.querySelector('#results .v9-result-card')&&(d.getElementById('v9MapSummary')||d.getElementById('results'));
    list?.scrollIntoView?.({behavior:w.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});
  }

  async function waitForStableShell(w,timeoutMs=30000){
    const deadline=Date.now()+timeoutMs;
    while(Date.now()<deadline){
      if(w.__TCC_V9_SHELL_CONFIG__&&typeof w.compare==='function'&&w.document.readyState!=='loading'&&w.document.getElementById('results')&&w.document.getElementById('simOperatorFilter'))return;
      await new Promise(resolve=>setTimeout(resolve,50));
    }
    if(!w.__TCC_V9_SHELL_CONFIG__)throw new Error('shell config unavailable');
    if(typeof w.compare!=='function')throw new Error('stable compare unavailable');
  }
  async function install(w){
    if(w.__TCC_V9_SHELL__?.ready)return w.__TCC_V9_SHELL__;
    if(w.__TCC_V9_SHELL__?.pending)return w.__TCC_V9_SHELL__;
    const cfg=w.__TCC_V9_SHELL_CONFIG__;
    if(!cfg||!['shadow','candidate'].includes(cfg.mode))throw new Error('shell config unavailable');
    const marker={mode:cfg.mode,candidateSha:cfg.observedCandidateSha,engineScopeCountries:(cfg.engineScopeCountries||[]).slice(),fallback:cfg.fallback||'legacy-compare',pending:true};
    w.__TCC_V9_SHELL__=marker;
    await waitForStableShell(w);
    normalizeLegacyChrome(w);
    installV9MobileLayout(w);
    const legacyCompare=w.compare;
    const publicData=loadVerifiedPublicData(w,cfg,String(cfg.runtimeBase||'.').replace(/\/$/,''));
    const enginePromise=publicData.then(remote=>createEngine(w,cfg,remote));
    const subscriptionCataloguePromise=publicData.then(remote=>loadSubscriptionCatalogue(w,cfg,remote?.fetchData));
    installCurrentPositionButton(w);
    installUsageHelpTab(w);
    installPreviewValidation(w,cfg);
    installBaseUpdatesFooter(w,cfg,publicData);
    installVersionWatch(w,cfg,publicData);
    installPowerTypeFilter(w);
    installRankingOption(w,cfg);
    installProgressiveSearchForm(w);
    installFloatingNavigation(w);
    bindCongestionToggles(w);
    bindTariffReviews(w);
    installOperatorMultiSelect(w);
    w.compare=async function(){
      if(cfg.preproductionIsolated===true){
        for(const id of ['v9BatteryCapacity','v9Consumption','v9MaxAc','v9MaxDc']){
          const field=w.document.getElementById(id);
          if(!field||!field.checkValidity()){
            field?.reportValidity();
            const status=w.document.getElementById('routeStatus');
            if(status)status.textContent='Vérifie les paramètres du véhicule avant de calculer.';
            return null;
          }
        }
      }
      const input=readInputs(w);if(cfg.mode==='shadow'){
      const stable=await legacyCompare.apply(this,arguments);enginePromise.then(engine=>executeV9(w,engine,cfg,input)).then(run=>diagnosticStore(w,{mode:'shadow',outcome:'v9-ok',countryCode:run.countryCode,stationCount:run.area?.stations?.length||0,rankedCount:run.rows.length,sourceErrors:run.area?.diagnostics?.errors?.length||0,routingErrors:run.area?.diagnostics?.routingErrorCount||0,partialRadius:run.partialRadius})).catch(err=>diagnosticStore(w,{mode:'shadow',outcome:'v9-fallback',reason:err.message}));return stable;
    }
      const pendingResults=w.document.getElementById('results');
      markSearch(w,true);
      if(cfg.preproductionIsolated===true){
        const pendingStatus=w.document.getElementById('routeStatus');
        if(pendingStatus)pendingStatus.textContent='Chargement des stations V9…';
        pendingResults?.setAttribute('aria-busy','true');
      }
      try{
        if(!await locatePostalCode(w,input)){
          const status=w.document.getElementById('routeStatus');if(status)status.innerHTML='<span class="warn">Précise ton départ.</span>';
          pendingResults?.removeAttribute('aria-busy');w.__TCCV9ShowResults=false;return null;
        }
        const engine=await enginePromise,run=await executeV9(w,engine,cfg,input);refreshOperatorOptions(w,run.area);renderSubscriptionSelector(w,subscriptionOptionsForArea(run.area,run.countryCode,await subscriptionCataloguePromise),run.countryCode,run.area?.stations||[]);renderCandidate(w,run.area,run.rows,input.originLabel||run.origin.label||input.originText);
        let currentRun=run;const pageSize=160;const navigateToPage=async (page,revealCount)=>{const wasMap=w.document.getElementById('v9MapSummary')?.dataset.v9View==='map';const nextInput={...input,stationOffset:Math.max(0,page*pageSize)};currentRun=await executeV9(w,engine,cfg,nextInput,run);currentRun.area.navigateToPage=navigateToPage;currentRun.area.revealCount=revealCount;renderCandidate(w,currentRun.area,currentRun.rows,input.originLabel||currentRun.origin.label||input.originText);if(wasMap&&w.document.getElementById('v9MapSummary')?.dataset.v9View!=='map')w.document.querySelector('.v9-view-map')?.click();return currentRun.area;};run.area.navigateToPage=navigateToPage;const resultsNode=w.document.getElementById('results');resultsNode.onclick=async event=>{const button=event.target.closest('.v9-prev-page,.v9-next-page');if(!button)return;button.disabled=true;try{const delta=button.matches('.v9-prev-page')?-pageSize:pageSize,nextInput={...input,stationOffset:Math.max(0,(Number(currentRun.area?.query?.stationOffset)||0)+delta)};await navigateToPage(nextInput.stationOffset/pageSize);w.document.querySelector('#v9MapSummary')?.scrollIntoView?.({block:'start'});}catch(error){button.disabled=false;diagnosticStore(w,{mode:'candidate',outcome:'pagination-error',reason:error.message});}};diagnosticStore(w,{mode:'candidate',outcome:'v9-ok',countryCode:run.countryCode,stationCount:run.area?.stations?.length||0,rankedCount:run.rows.length,selectedSubscriptionCount:run.selectedSubscriptions.length,sourceErrors:run.area?.diagnostics?.errors?.length||0,routingErrors:run.area?.diagnostics?.routingErrorCount||0});return run.area;}catch(err){
        diagnosticStore(w,{mode:'candidate',outcome:'v9-error',reason:err.message,operatorIds:input.operatorIds||[]});
        if(err.code==='TCC_V9_REQUIRED_SOURCE_FAILED'){
          const engine=await enginePromise,status=w.document.getElementById('routeStatus'),results=w.document.getElementById('results');
          if(status)status.innerHTML='<span class="warn">Recherche incomplète.</span>';
          if(results)results.innerHTML='';
          renderMissingSources(w,{failedSources:err.failures,sourceCatalogue:engine.__tccSources});
          return null;
        }
        w.document.getElementById('v9MissingSources')?.remove();
        if(cfg.preproductionCandidateBase||input.operatorIds?.length){
          const status=w.document.getElementById('routeStatus'),results=w.document.getElementById('results');
          if(status)status.innerHTML='<span class="warn">'+(cfg.preproductionCandidateBase?'Le candidat de préproduction isolé n’a pas pu être chargé.':'Le calcul V9 a échoué pour le filtre opérateur sélectionné.')+'</span>';
          if(results)results.innerHTML='<div class="warn">Les résultats filtrés n’ont pas pu être recalculés : '+esc(err.message||'erreur inconnue')+'. Relance la simulation après vérification de la source.</div>';
          return null;
        }
        return legacyCompare.apply(this,arguments);
      }finally{
        pendingResults?.removeAttribute('aria-busy');
        markSearch(w,false);
      }
    };
    marker.pending=false;marker.ready=true;
    return marker;
  }
  return{operatorDisplayName,registerWording,countriesInReach,prepareCountries,POSTAL_COUNTRIES,postalCode,postalPlaces,locatePostalCode,openingAt,openingLines,openFirst,arrivalOf,siteAccess,realEvses,unverifiedAcPower,loadVerifiedPublicData,missingSourcesText,versionState,installVersionWatch,sharedLocationKey,physicalSiteGroups,mergeTwinPoints,sharedSiteRoutes,estimatedRoutes,installRankingOption,inPhysicalSite,reviewedPhysicalSite,venissieuxPair,hasReviewedPublicAccessHold,renderTariffReview,sortScenarioRows,scenarioRows,tariffReviewReport,bindTariffReviews,congestionLaneKey,congestionAdjustedTotal,bindCongestionToggles,tariffLaneState,tariffGroupSignature,consistentLaneEvaluation,unverifiedFranceDcPower,guardUnverifiedPowerOffers,displayAmount,verifiedExchangeRates,rankingWeights,rankRows,combineDateTime,dcCurve,readInputs,buildSession,rowsFromArea,groupRows,stationCards,pdcEntries,powerLaneSummary,evseIdentityLabels,renderStationCard,powerLines,formatMinutes,tariffRateLabels,appliedTariffRateLabels,baseTariffsForPower,renderPowerLines,renderTariffs,feeBreakdown,sessionCostRows,formatCurrencyAmount,stationBaseSource,stationDisplayName,variantsByPower,offerAppliesToEvseGroup,electraPlusOffers,guardElectraDirectCongestion,partitionElectraDirectPdcGroups,guardElectraDirectPdcCoverage,selectedSubscriptions,selectedSubscriptionsForConfig,saveSelectedSubscriptions,subscriptionLabel,subscriptionOptionsForArea,loadSubscriptionCatalogue,renderSubscriptionSelector,renderMapSummary,mapGroups,renderStationLinks,areaFiltersFromInputs,countryQueryMode,variantMatchesFilters,installV9MobileLayout,addressLabel,markSearch,installCurrentPositionButton,installFloatingNavigation,installOperatorMultiSelect,installPowerTypeFilter,installRankingOption,installProgressiveSearchForm,refreshOperatorOptions,operatorRows,executeV9,install};

});
