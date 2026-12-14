/**
 * Centralized public site content for Togs & Dogs.
 *
 * Pilot rule (owner decision B1, 2026-12-14): publish only verified business
 * information. Insurance, certification, photo-update, testimonial, pricing and
 * service-area claims were removed because they are not verified. Add them back
 * here only with content Ryan has confirmed.
 */

export const siteContent = {
  brandName: "Togs & Dogs",

  services: [
    {
      id: "walking",
      title: "Dog Walking",
      emoji: "🐕",
      description: "Walks for energetic pups or dogs who just need a midday break.",
    },
    {
      id: "sitting",
      title: "Pet Sitting",
      emoji: "🐱",
      description: "Care visits in the comfort of your own home.",
    },
    {
      id: "overnight",
      title: "Overnight Stays",
      emoji: "🏡",
      description: "Overnight care for pets who do best with company and their usual routine.",
    }
  ],
};
