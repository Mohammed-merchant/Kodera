// The industries the marketing site speaks to. The agent itself adapts to any business: these
// are examples with their own page (/industries/<slug>). Claims stay to what the product does.
import type { LucideIcon } from "lucide-react";
import { Building2, Car, GraduationCap, HeartPulse, Hotel, Scale, Scissors, UtensilsCrossed } from "lucide-react";

export type Turn = { who: "caller" | "agent"; text: string };

export type Industry = {
  slug: string;
  name: string;
  short: string; // one line for cards
  icon: LucideIcon;
  headline: string;
  sub: string;
  pains: string[];
  jobs: { title: string; body: string }[];
  call: Turn[];
  form: string; // the demo form's industry value
};

export const INDUSTRIES: Industry[] = [
  {
    slug: "clinics",
    name: "Clinics & hospitals",
    short: "Appointments, reminders, and urgent calls sent straight to the doctor.",
    icon: HeartPulse,
    headline: "Every patient call answered, even at 2 AM.",
    sub: "Patients book, move and cancel appointments by phone while your front desk looks after the people in the room. Emergencies go straight to the doctor's phone.",
    pains: ["The phone rings while reception is busy with a patient", "Missed calls after hours become patients for the clinic down the road", "No-shows leave empty slots in the day"],
    jobs: [
      { title: "Books from your real schedule", body: "Offers free times per doctor and books them, with no double bookings." },
      { title: "Reminder calls", body: "Calls each patient before their appointment to confirm, cancel or reschedule." },
      { title: "Emergency hand-over", body: "When a caller describes an emergency, the call moves to the doctor's phone at once." },
      { title: "Built for health data", body: "Encrypted recordings, an access log and automatic deletion, designed to HIPAA standards." },
    ],
    call: [
      { who: "agent", text: "Good evening, City Care Clinic. How can I help you?" },
      { who: "caller", text: "I'd like to see Dr Mehta tomorrow if possible." },
      { who: "agent", text: "Dr Mehta has 10:30 AM or 4 PM tomorrow. Which suits you?" },
      { who: "caller", text: "4 PM, please. It's for Ravi Shah." },
      { who: "agent", text: "Done: Ravi Shah, tomorrow at 4 PM with Dr Mehta. We'll call you an hour before." },
    ],
    form: "clinic",
  },
  {
    slug: "real-estate",
    name: "Real estate",
    short: "Qualifies buyers and books site visits from every enquiry.",
    icon: Building2,
    headline: "Turn every property enquiry into a site visit.",
    sub: "Buyers call about a listing at any hour. Answoro asks the right questions, notes budget and timing, and books the visit before they call the next agent.",
    pains: ["Leads from portals call when your team is out on site visits", "Agents spend hours on calls that never buy", "Callers hang up when they reach voicemail"],
    jobs: [
      { title: "Qualifies every lead", body: "Asks about budget, location, size and timing, and saves the answers." },
      { title: "Books site visits", body: "Finds a time that suits the buyer and your team." },
      { title: "Hot leads first", body: "Serious buyers reach your team at once by e-mail or webhook." },
      { title: "Callbacks on request", body: "Notes who wants a call back, and why, for the right agent." },
    ],
    call: [
      { who: "agent", text: "Skyline Homes, good afternoon. Are you calling about a property?" },
      { who: "caller", text: "Yes, the 2 BHK in Powai. Is it still available?" },
      { who: "agent", text: "It is. May I ask your budget and when you plan to move?" },
      { who: "caller", text: "Around 1.5 crore, in the next three months." },
      { who: "agent", text: "That fits well. Shall I book a site visit this Saturday at 11 AM?" },
    ],
    form: "real_estate",
  },
  {
    slug: "restaurants",
    name: "Restaurants & cafés",
    short: "Takes table bookings and answers the questions callers always ask.",
    icon: UtensilsCrossed,
    headline: "Book every table, even in the dinner rush.",
    sub: "During service nobody has time for the phone. Answoro takes reservations and answers questions on timings, menu and parking, so the floor team can serve.",
    pains: ["The phone rings during the busiest hour", "Bookings get lost on paper", "The same five questions all day long"],
    jobs: [
      { title: "Table reservations", body: "Takes the date, time, party size and name, and confirms them." },
      { title: "Answers FAQs", body: "Opening hours, menu, location and parking, in your own words." },
      { title: "Large parties and events", body: "Collects the details and passes them to the manager." },
      { title: "Messages", body: "Anything else becomes a message for your team." },
    ],
    call: [
      { who: "agent", text: "Hello, Spice Route. Would you like to book a table?" },
      { who: "caller", text: "Yes, for six people this Friday at 8." },
      { who: "agent", text: "Friday at 8 PM for six. May I have a name for the booking?" },
      { who: "caller", text: "Kapoor. Do you have parking?" },
      { who: "agent", text: "Booked for Kapoor. Yes, there is free valet parking at the entrance." },
    ],
    form: "restaurant",
  },
  {
    slug: "salons",
    name: "Salons & spas",
    short: "Fills the appointment book while your team is with clients.",
    icon: Scissors,
    headline: "Your appointment book, filled by phone.",
    sub: "Stylists can't answer the phone with scissors in hand. Answoro books services, reschedules, and reminds clients, so chairs stay full.",
    pains: ["Calls come in while every stylist is busy", "Clients forget appointments", "Weekend calls go unanswered"],
    jobs: [
      { title: "Books services", body: "Knows your services and durations, and offers real free times." },
      { title: "Reminder calls", body: "Calls clients before their visit so fewer forget." },
      { title: "Reschedules politely", body: "Moves or cancels a booking in the same call." },
      { title: "Prices and offers", body: "Answers with your own price list and current offers." },
    ],
    call: [
      { who: "agent", text: "Glow Salon, good morning. What can I book for you?" },
      { who: "caller", text: "A haircut and colour, sometime on Sunday." },
      { who: "agent", text: "Sunday I have 11 AM or 3 PM with Priya. Which works?" },
      { who: "caller", text: "3 PM is great." },
      { who: "agent", text: "Booked: haircut and colour, Sunday 3 PM with Priya. See you then!" },
    ],
    form: "salon",
  },
  {
    slug: "auto-service",
    name: "Auto service & dealers",
    short: "Books service slots and test drives, and answers status calls.",
    icon: Car,
    headline: "Book service slots without tying up the workshop.",
    sub: "Customers call to book a service, ask about a repair or a test drive. Answoro handles the booking and takes a message for everything else.",
    pains: ["Advisors are on the workshop floor", "Test drive enquiries go cold", "Calls pile up first thing in the morning"],
    jobs: [
      { title: "Service bookings", body: "Collects the car, the problem and a convenient slot." },
      { title: "Test drives", body: "Books a test drive and notes the model of interest." },
      { title: "Messages for advisors", body: "Status questions become a clear message for the right person." },
      { title: "Reminders", body: "A call before the slot, so cars arrive on time." },
    ],
    call: [
      { who: "agent", text: "Prime Motors service desk. How can I help?" },
      { who: "caller", text: "I need a general service for my Creta." },
      { who: "agent", text: "We have Thursday at 9 AM or Friday at 2 PM. Which do you prefer?" },
      { who: "caller", text: "Thursday at 9." },
      { who: "agent", text: "Done: Creta general service, Thursday 9 AM. We'll remind you the day before." },
    ],
    form: "auto",
  },
  {
    slug: "legal",
    name: "Law firms & consultants",
    short: "Takes new-client enquiries and books consultations.",
    icon: Scale,
    headline: "Never miss a new client between meetings.",
    sub: "While you're in court or with a client, Answoro answers, learns what the caller needs and books a consultation, so no enquiry goes to another firm.",
    pains: ["You can't take calls in meetings", "New clients won't leave a voicemail", "Admin time spent on first calls"],
    jobs: [
      { title: "New-client intake", body: "Notes the matter, urgency and contact details." },
      { title: "Books consultations", body: "Offers times from your calendar." },
      { title: "Messages", body: "Existing clients leave a clear message for the right person." },
      { title: "Discreet by design", body: "Recordings and transcripts are encrypted; you choose how long they are kept." },
    ],
    call: [
      { who: "agent", text: "Shah & Associates, good morning. How can I help you?" },
      { who: "caller", text: "I need advice on a property dispute." },
      { who: "agent", text: "I can book a first consultation. Is tomorrow at 12 PM convenient?" },
      { who: "caller", text: "Yes, that works." },
      { who: "agent", text: "Booked for tomorrow at 12 PM. You'll get the details shortly." },
    ],
    form: "legal",
  },
  {
    slug: "hotels",
    name: "Hotels & homestays",
    short: "Answers booking enquiries and guest questions around the clock.",
    icon: Hotel,
    headline: "A front desk that never sleeps.",
    sub: "Guests call from every time zone. Answoro answers questions on rooms, check-in and directions, and passes booking requests to your team.",
    pains: ["Night calls go unanswered", "Reception is busy with check-ins", "Guests ask the same questions"],
    jobs: [
      { title: "Booking enquiries", body: "Takes dates, guests and room type for your team to confirm." },
      { title: "Guest questions", body: "Check-in times, breakfast, parking and directions." },
      { title: "Multilingual", body: "English, Hindi and Gujarati on the same line." },
      { title: "Messages", body: "Special requests become a message for reception." },
    ],
    call: [
      { who: "agent", text: "Hotel Lakeview, good evening. How may I help?" },
      { who: "caller", text: "Do you have a room for two on the 14th?" },
      { who: "agent", text: "I'll note that: two guests, the 14th. Which room type would you like?" },
      { who: "caller", text: "A deluxe room, please." },
      { who: "agent", text: "Noted. Our team will confirm your deluxe room within the hour." },
    ],
    form: "hotel",
  },
  {
    slug: "education",
    name: "Schools & coaching",
    short: "Answers admission enquiries and books campus visits.",
    icon: GraduationCap,
    headline: "Answer every admission enquiry.",
    sub: "In admission season the phone never stops. Answoro answers questions on courses, fees and timings, and books counselling sessions.",
    pains: ["Hundreds of calls in admission season", "Parents call after office hours", "Counsellors repeat the same answers"],
    jobs: [
      { title: "Course and fee questions", body: "Answers with your own information." },
      { title: "Counselling sessions", body: "Books a visit or a call with a counsellor." },
      { title: "Leads", body: "Saves each enquiry with the student's class and interest." },
      { title: "Callbacks", body: "Notes who wants a call back for your team." },
    ],
    call: [
      { who: "agent", text: "Bright Future Academy. How can I help you today?" },
      { who: "caller", text: "I want to know about JEE coaching for class 11." },
      { who: "agent", text: "Batches start in June, mornings or evenings. Shall I book a counselling visit?" },
      { who: "caller", text: "Yes, on Saturday." },
      { who: "agent", text: "Booked for Saturday at 10 AM. We look forward to meeting you." },
    ],
    form: "education",
  },
];

export const industryBySlug = (slug: string) => INDUSTRIES.find((i) => i.slug === slug);
