/** How travellers browse: friendly groups over the property categories (D85, D105). */
export const CATEGORIES = [
  { key: "hotels", types: ["hotel", "boutique_hotel", "motel", "inn"], icon: "building" },
  { key: "guest_houses", types: ["guest_house", "country_house"], icon: "home" },
  { key: "bnb", types: ["bed_and_breakfast"], icon: "coffee" },
  { key: "self_catering", types: ["self_catering", "holiday_home", "serviced_apartments", "aparthotel"], icon: "key" },
  { key: "safari", types: ["safari_lodge", "tented_camp"], icon: "tent" },
  { key: "lodges", types: ["lodge"], icon: "tree" },
  { key: "resorts", types: ["resort"], icon: "waves" },
  { key: "farm_stays", types: ["farm_stay"], icon: "sun" },
  { key: "budget", types: ["hostel", "camp"], icon: "backpack" },
] as const;

export type CategoryKey = (typeof CATEGORIES)[number]["key"];

export const AMENITIES = ["wi-fi", "pool", "breakfast", "parking", "air conditioning", "restaurant", "bar", "spa", "gym", "game drives", "airport shuttle", "pet friendly"];
