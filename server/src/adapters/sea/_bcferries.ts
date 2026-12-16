/**
 * Which ships on the water are BC Ferries, and which route each one works.
 *
 * AIS gives a name and an MMSI and nothing else: a 139 m "Queen Of Oak Bay" moored at Horseshoe
 * Bay is, to the vessel layer, an anonymous passenger ship. The fleet is published and small, so
 * this is a list of it -- by name, because a name is what the AIS transmitter sends and what a
 * reader recognises, with the MMSI recorded beside it as confirmation when one is seen.
 *
 * Matching is on the name alone, normalized, because AIS names are upper case, @-padded and
 * sometimes truncated: the Queen of New Westminster transmits "QUEEN OF NEW WEST". Short forms
 * that the fleet actually sends are listed as aliases rather than guessed at with a pattern,
 * which would catch "Island Princess" and "Northern Dancer" and other ships that are not ferries.
 *
 * The route each vessel usually works is its assignment, not an observation: BC Ferries moves
 * ships between routes for refits and peak sailings. It is used to pick which line to draw and
 * is labelled as the usual assignment wherever it is shown. What the ship is doing right now is
 * its AIS position, and that is observed.
 */

export interface FerryShip {
  name: string;
  /** GTFS route_id in data/bc-ferries.json, when the route touches the frame */
  route?: string;
  /** where she usually runs, in words */
  where: string;
  /** MMSI, once one has been seen transmitting under this name */
  mmsi?: string;
}

/** route ids are those of the Trillium feed; only the six that reach the frame are set. */
const TSA_SWB = '12443', TSA_DUK = '12393', TSA_SGI = '12422', HSB_NAN = '12444', HSB_LNG = '12394', HSB_BOW = '12400';

/** The fleet, by the name each ship transmits. Aliases are the truncations seen on the air. */
const FLEET: (FerryShip & { alias?: string[] })[] = [
  // Tsawwassen - Swartz Bay
  { name: 'Spirit Of British Columbia', route: TSA_SWB, where: 'Tsawwassen – Swartz Bay', alias: ['Spirit Of British Col', 'Spirit Of Br Columbia'] },
  { name: 'Spirit Of Vancouver Island', route: TSA_SWB, where: 'Tsawwassen – Swartz Bay', alias: ['Spirit Of Vancouver I', 'Spirit Of Vanc Island'] },
  { name: 'Coastal Celebration', route: TSA_SWB, where: 'Tsawwassen – Swartz Bay' },
  { name: 'Queen Of New Westminster', route: TSA_SWB, where: 'Tsawwassen – Swartz Bay', alias: ['Queen Of New West'] },
  // Tsawwassen - Duke Point
  { name: 'Coastal Inspiration', route: TSA_DUK, where: 'Tsawwassen – Duke Point' },
  { name: 'Queen Of Alberni', route: TSA_DUK, where: 'Tsawwassen – Duke Point' },
  { name: 'Queen Of Cowichan', route: TSA_DUK, where: 'Tsawwassen – Duke Point' },
  // Tsawwassen - Southern Gulf Islands
  { name: 'Salish Eagle', route: TSA_SGI, where: 'Tsawwassen – Southern Gulf Islands' },
  { name: 'Salish Raven', route: TSA_SGI, where: 'Tsawwassen – Southern Gulf Islands' },
  { name: 'Salish Heron', route: TSA_SGI, where: 'Tsawwassen – Southern Gulf Islands' },
  { name: 'Mayne Queen', route: TSA_SGI, where: 'the Southern Gulf Islands' },
  { name: 'Salish Orca', where: 'Powell River – Comox' },
  // Horseshoe Bay - Departure Bay
  { name: 'Coastal Renaissance', route: HSB_NAN, where: 'Horseshoe Bay – Departure Bay' },
  { name: 'Queen Of Oak Bay', route: HSB_NAN, where: 'Horseshoe Bay – Departure Bay' },
  { name: 'Queen Of Coquitlam', route: HSB_NAN, where: 'Horseshoe Bay – Departure Bay' },
  // Horseshoe Bay - Langdale
  { name: 'Queen Of Surrey', route: HSB_LNG, where: 'Horseshoe Bay – Langdale' },
  { name: 'Island Aurora', route: HSB_LNG, where: 'Horseshoe Bay – Langdale' },
  // Horseshoe Bay - Snug Cove (Bowen Island)
  { name: 'Queen Of Capilano', route: HSB_BOW, where: 'Horseshoe Bay – Snug Cove' },
  // elsewhere on the coast, named so a visiting ship is recognised rather than left anonymous
  { name: 'Queen Of Cumberland', where: 'the Southern Gulf Islands' },
  { name: 'Island Sky', where: 'Earls Cove – Saltery Bay' },
  { name: 'Island Discovery', where: 'Powell River – Texada Island' },
  { name: 'Island Gwawis', where: 'Port McNeill – Alert Bay' },
  { name: 'Island Kwigwis', where: 'Buckley Bay – Denman Island' },
  { name: 'Island Nagalis', where: 'Campbell River – Quadra Island' },
  { name: 'Island Certitude', where: 'Nanaimo Harbour – Gabriola Island' },
  { name: 'Island Solace', where: 'Nanaimo Harbour – Gabriola Island' },
  { name: 'Baynes Sound Connector', where: 'Buckley Bay – Denman Island' },
  { name: 'Skeena Queen', where: 'Swartz Bay – Fulford Harbour' },
  { name: 'Bowen Queen', where: 'the Gulf Islands' },
  { name: 'Powell River Queen', where: 'Campbell River – Quadra Island' },
  { name: 'Howe Sound Queen', where: 'the Gulf Islands' },
  { name: 'Quinsam', where: 'Nanaimo Harbour – Gabriola Island' },
  { name: 'Quinitsa', where: 'Buckley Bay – Denman Island' },
  { name: 'Klitsa', where: 'Brentwood Bay – Mill Bay' },
  { name: 'Kahloke', where: 'Hornby Island' },
  { name: 'Kwuna', where: 'Skidegate – Alliford Bay' },
  { name: 'Tachek', where: 'the central coast' },
  { name: 'Northern Expedition', where: 'Port Hardy – Prince Rupert' },
  { name: 'Northern Adventure', where: 'Prince Rupert – Haida Gwaii' },
  { name: 'Northern Sea Wolf', where: 'Port Hardy – Bella Coola' },
];

const key = (s: unknown) => String(s ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
const INDEX = new Map<string, FerryShip>();
for (const s of FLEET) { const { alias, ...ship } = s; INDEX.set(key(s.name), ship); for (const a of alias ?? []) INDEX.set(key(a), ship); }

/** MMSIs seen transmitting under a fleet name, so the registry can record what was observed. */
export const seenMmsi = new Map<string, string>();

/**
 * Is this ship BC Ferries? Name must match the fleet. An MMSI, when present, must be Canadian
 * (MID 316) -- the same name on a foreign flag is a different ship.
 */
export function bcFerry(name: unknown, mmsi?: string): FerryShip | undefined {
  const s = INDEX.get(key(name));
  if (!s) return undefined;
  if (mmsi && !mmsi.startsWith('316')) return undefined;
  if (mmsi) { seenMmsi.set(s.name, mmsi); if (!s.mmsi) s.mmsi = mmsi; }
  return s;
}

/** Every ship in the list, with whatever MMSI has been observed. For the report and the registry. */
export const fleet = () => FLEET.map(({ alias, ...s }) => ({ ...s, mmsi: seenMmsi.get(s.name) ?? s.mmsi }));
