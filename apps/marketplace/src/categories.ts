/** How travellers browse: friendly groups over the property categories (D85, D105). */
export const CATEGORIES = [
  { key: "hotels", types: ["hotel", "boutique_hotel", "motel", "inn"], icon: "🏨" },
  { key: "guest_houses", types: ["guest_house", "country_house"], icon: "🏡" },
  { key: "bnb", types: ["bed_and_breakfast"], icon: "☕" },
  { key: "self_catering", types: ["self_catering", "holiday_home", "serviced_apartments", "aparthotel"], icon: "🔑" },
  { key: "safari", types: ["safari_lodge", "tented_camp"], icon: "🦁" },
  { key: "lodges", types: ["lodge"], icon: "🌿" },
  { key: "resorts", types: ["resort"], icon: "🌴" },
  { key: "farm_stays", types: ["farm_stay"], icon: "🌾" },
  { key: "budget", types: ["hostel", "camp"], icon: "🎒" },
] as const;

export type CategoryKey = (typeof CATEGORIES)[number]["key"];

export const AMENITIES = ["wi-fi", "pool", "breakfast", "parking", "air conditioning", "restaurant", "bar", "spa", "gym", "game drives", "airport shuttle", "pet friendly"];
