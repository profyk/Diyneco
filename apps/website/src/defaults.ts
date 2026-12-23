/**
 * Built-in pages shown until the same address is published from Admin > Website. They describe
 * only what Diyneco really does: no invented figures, customers or quotes.
 */

type Block = { type: string; [k: string]: unknown };

const art = (name: string, alt: string) => ({ url: `/images/hotel/${name}.svg`, alt, width: 1200, height: 800 });

/**
 * Illustrations bundled with the site (public/images/hotel), used by the built-in pages under
 * ids that cannot clash with uploaded images. They are drawings, not photos of real hotels;
 * real photos are uploaded and published from Admin > Website. The one photo is the founder's
 * own portrait, for /about.
 */
export const DEFAULT_MEDIA: Record<string, { url: string; alt: string; width: number; height: number }> = {
  "builtin-devices": art("devices", "A guest tablet, a kitchen display and a staff phone showing the same room-service order"),
  "builtin-rooms": art("rooms", "A guest room with a tablet on the bedside table"),
  "builtin-reception": art("reception", "A hotel reception desk"),
  "builtin-kitchen": art("kitchen", "A hotel kitchen with an order display on the wall"),
  "builtin-restaurant": art("restaurant", "A hotel restaurant set for dinner"),
  "builtin-outside": art("outside", "A hotel building on a sunny day"),
  "builtin-pool": art("pool", "A hotel pool with loungers"),
  "builtin-founder": { url: "/images/people/profy-d-keakile.jpg", alt: "Profy D Keakile, founder of Diyneco", width: 960, height: 1200 },
};

/** Why Diyneco exists (/about). Says what works today and what is still being built. */
const WHY_WE_BUILT_IT = `
# One guest, too many systems

A guest sees one hotel. The team behind it often works across several: one system for reservations, another for guest details, and separate processes for room service, restaurant orders and payments. Restaurants manage table bookings, floor layouts and orders in different tools. Conferences and other services add even more.

For the business, that means extra admin, scattered information and less time for guests. For guests, it means gaps in communication and none of the convenience they expect from modern technology.

# The question that started Diyneco

> Why should hospitality businesses depend on disconnected systems when everything they do serves the same guest?

We could not find a good reason. So we set out to bring the essential parts of hospitality into one connected system.

# What we are building

It starts inside the property. Today, a guest can order from the tablet in their room. The kitchen sees the order at once, room service delivers it, and it lands on the guest's bill.

We are now working on the rest of the journey: finding a place to stay, booking it, reserving a restaurant table and choosing where to sit. Each step should connect to the next, not live in another app.

# Technology that stays out of the way

Owners should be able to see and control what is happening in their business. Their teams should have tools that help them serve people, not more screens to manage. That should be true for an independent guest house as much as for a growing hotel group.

Better-connected businesses create better guest experiences. That is why we built Diyneco.
`;

/** The founder's own words (/about). */
const FOUNDER_STORY = `
**Profy D Keakile**, Founder of Diyneco

I am an entrepreneur driven by a passion for innovation, business development and turning ideas into meaningful solutions. I have always believed that great businesses begin with a vision, the courage to take the first step, and the determination to turn that vision into reality.

My passion for entrepreneurship goes beyond simply starting businesses. I am passionate about identifying opportunities, understanding challenges, developing solutions and building companies that create lasting value.

I founded Diyneco with a vision to transform the way the hospitality and restaurant industries operate through technology. I recognised an opportunity to bring different aspects of hospitality management together into one connected digital ecosystem, helping hotels, guest houses, lodges and restaurants improve their operations while delivering better experiences to their customers.

I believe technology should simplify business operations, empower businesses of all sizes and create opportunities for growth. This belief is at the heart of Diyneco.

My ambition is not simply to build another software company. It is to establish a technology business with international reach, one that continuously innovates, adapts to the evolving needs of the hospitality industry and delivers solutions that businesses can depend on.

As an entrepreneur, I understand that building something meaningful requires patience, resilience, continuous learning and the willingness to challenge conventional thinking. I approach every new idea as an opportunity to create something valuable.

My vision is to build businesses that do not just participate in the future, but help shape it.

Welcome to Diyneco.
`;

export const DEFAULT_PAGES: Record<string, { title: string; description: string; blocks: Block[] }> = {
  "": {
    title: "Hotel operations in one place",
    description:
      "Guest tablets, kitchen displays, room service, billing and reports for hotels, lodges and guest houses.",
    blocks: [
      {
        type: "hero",
        eyebrow: "For hotels, lodges and guest houses",
        heading: "Run every order, room and bill from one place",
        subheading:
          "Guests order from the tablet in their room. The kitchen sees it at once, room service delivers it, and it lands on the guest's bill without anyone re-typing a thing.",
        primary: { label: "Start free trial", href: "/signup" },
        secondary: { label: "Book a demo", href: "/demo" },
        image_id: "builtin-devices",
      },
      {
        type: "features",
        heading: "Everything your team uses, connected",
        intro: "One system behind every screen, so nothing gets lost between reception, the kitchen and the guest.",
        items: [
          { title: "Guest room tablets", body: "Menus, ordering, requests for towels or cleaning, and hotel information in every room. Each new guest starts fresh: checkout clears the tablet.", image_id: "builtin-rooms" },
          { title: "Kitchen display", body: "Orders arrive the moment they are placed, by station, with a sound, large touch targets and a high-visibility mode.", image_id: "builtin-kitchen" },
          { title: "Reception and room service", body: "Reception checks guests in and out; runners see what is ready, pick it up and confirm delivery from their phone.", image_id: "builtin-reception" },
          { title: "Bills that add up", body: "Orders post to the room's bill automatically. Payments, tips and invoices reconcile to the cent." },
          { title: "Roles and approvals", body: "Owners, managers and staff each see what they need. Sensitive actions need a PIN, and adjustments need a second person." },
          { title: "Reports and daily close", body: "Revenue, payments, occupancy and kitchen times, ready for the end of each day." },
        ],
      },
      {
        type: "gallery",
        heading: "Made for every part of your property",
        intro: "From the rooms to the kitchen, the restaurant and the pool, every team works from the same system.",
        show_filters: true,
        items: [
          { image_id: "builtin-rooms", caption: "Guest rooms: order and ask from the tablet", category: "rooms" },
          { image_id: "builtin-reception", caption: "Reception: check-in, bills and requests", category: "reception" },
          { image_id: "builtin-kitchen", caption: "Kitchen: orders on the display, by station", category: "kitchen" },
          { image_id: "builtin-restaurant", caption: "Restaurant: charge meals to the room", category: "restaurant" },
          { image_id: "builtin-pool", caption: "Poolside: room service where guests are", category: "pool" },
          { image_id: "builtin-outside", caption: "Hotels, lodges and guest houses", category: "outside" },
        ],
      },
      {
        type: "steps",
        heading: "Up and running in a day",
        items: [
          { title: "Register your property", body: "Choose your country; currency, time zone and tax defaults follow." },
          { title: "Add rooms and your menu", body: "Room types, rooms, menu categories and items with prices." },
          { title: "Set up the tablets", body: "Pair each room tablet and kitchen display with a code from the Merchant app." },
          { title: "Take your first order", body: "Guests order, the kitchen prepares, room service delivers, the bill updates." },
        ],
      },
      { type: "pricing", heading: "Simple pricing", intro: "Pick a plan by the size of your property. Start with a free trial." },
      {
        type: "faq",
        heading: "Questions",
        items: [
          { question: "Is there a free trial?", answer: "Yes. Nothing is charged during the trial, and you choose a plan when you are ready." },
          { question: "Which tablets do I need?", answer: "Android tablets for guest rooms and the kitchen display. Staff can use the web apps on any modern browser." },
          { question: "Which currencies and countries do you support?", answer: "Prices and bills use your country's currency, with its tax name and rate as a starting point. Registration opens country by country." },
          { question: "Who can see guest information?", answer: "Only your own staff, according to their role. Diyneco staff see account totals, never guest records." },
        ],
      },
      {
        type: "cta",
        heading: "See it working in your property",
        body: "Start a free trial, or let us walk you through it.",
        primary: { label: "Start free trial", href: "/signup" },
        secondary: { label: "Book a demo", href: "/demo" },
      },
    ],
  },
  about: {
    title: "About",
    description: "Why we built Diyneco: one connected system for hotels, lodges, guest houses and restaurants. Meet our founder, Profy D Keakile.",
    blocks: [
      {
        type: "hero",
        eyebrow: "Why we built Diyneco",
        heading: "We saw an industry that deserved better",
        subheading: "Hospitality is one connected experience. The technology behind it should be too.",
        primary: { label: "Book a demo", href: "/demo" },
        secondary: { label: "Contact us", href: "/contact" },
        image_id: "builtin-restaurant",
      },
      { type: "rich_text", body: WHY_WE_BUILT_IT },
      { type: "split", heading: "Meet our founder", body: FOUNDER_STORY, image_id: "builtin-founder", image_side: "left" },
      {
        type: "cta",
        heading: "See Diyneco in your property",
        body: "Start a free trial, or let us walk you through it.",
        primary: { label: "Start free trial", href: "/signup" },
        secondary: { label: "Book a demo", href: "/demo" },
      },
    ],
  },
  contact: {
    title: "Contact us",
    description: "Questions about Diyneco? Send us a message.",
    blocks: [{ type: "lead_form", kind: "contact", heading: "Contact us", intro: "We usually reply within one working day." }],
  },
  demo: {
    title: "Book a demo",
    description: "See Diyneco in action for your hotel, lodge or guest house.",
    blocks: [
      {
        type: "lead_form",
        kind: "demo",
        heading: "Book a demo",
        intro: "Tell us about your property and we will show you how Diyneco would work there.",
      },
    ],
  },
};

export const DEFAULT_NAV = [
  { label: "Product", href: "/" },
  { label: "Pricing", href: "/pricing" },
  { label: "Blog", href: "/blog" },
  { label: "Contact", href: "/contact" },
];
