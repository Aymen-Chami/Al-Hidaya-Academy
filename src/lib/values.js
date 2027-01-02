// The school's six values, in the order that spells GROWTH. Stars are given for one of them.
import grace from "../assets/values/grace.png";
import respect from "../assets/values/respect.png";
import responsibility from "../assets/values/responsibility.png";
import excellence from "../assets/values/excellence.png";
import patience from "../assets/values/patience.png";
import brotherhood from "../assets/values/brotherhood.png";

export const VALUES = [
  { value: "grace", label: "Give Grace", image: grace },
  { value: "respect", label: "Respect Others", image: respect },
  { value: "responsibility", label: "Own Your Responsibilities", image: responsibility },
  { value: "excellence", label: "Work Toward Excellence", image: excellence },
  { value: "patience", label: "Take Time to Grow", image: patience },
  { value: "brotherhood", label: "Help One Another", image: brotherhood },
];

// Stars given before the values had one of these two reasons.
export const starReason = (reason) => VALUES.find((v) => v.value === reason)?.label ?? { behavior: "Behavior", classwork: "Class work" }[reason];

// The value of the week, for parents: what it means, and a new idea and question each time it comes back.
const AT_HOME = {
  grace: {
    about: "Rahmah is mercy: being kind and forgiving, even when someone makes a mistake.",
    tries: ["When someone spills, forgets or gets upset, answer with a kind word first.", "Let each person at dinner tell about a time someone was kind to them.", "Choose one person to forgive today, and tell them gently."],
    asks: ["What does rahmah mean, and who showed it this week?", "How does it feel when someone forgives you?", "What can you say to a friend who made a mistake?"],
  },
  respect: {
    about: "Adab is good manners: in how we speak, how we listen, and how we treat others.",
    tries: ["Begin with salaam each time someone comes home.", "Let each person finish speaking before the next one starts.", "Call a grandparent or an older relative and ask how they are."],
    asks: ["What does good adab look like in class?", "How do we show respect to someone who is speaking?", "Which polite words did you use today?"],
  },
  responsibility: {
    about: "Amanah is trust: taking care of what we were given, and doing what we said we would do.",
    tries: ["Give your child one small job that is theirs all week.", "Pack the bag for Sunday together on Saturday evening.", "Ask your child to look after something that belongs to the whole family."],
    asks: ["What does amanah mean, and what is trusted to you?", "What can you do when you forget a promise?", "Which job at home are you proud of?"],
  },
  excellence: {
    about: "Ihsan is doing things beautifully and with care, even when nobody is watching.",
    tries: ["Choose one small task and do it slowly and well, together.", "Practice a surah you already know, and make it sound even more beautiful.", "Tidy one corner of the house as if a guest were coming."],
    asks: ["What does ihsan mean?", "What did you do this week with extra care?", "What would you like to do even better next time?"],
  },
  patience: {
    about: "Sabr is patience: staying calm, waiting, and trying again when something is hard.",
    tries: ["Pick something hard and try it for five minutes every day.", "Play a game where everyone has to wait for their turn.", "When you have to wait together, take three slow breaths."],
    asks: ["What does sabr mean, and when did you need it?", "What was hard at first and is easier now?", "What helps you stay calm?"],
  },
  brotherhood: {
    about: "Ukhuwwah is brotherhood and sisterhood: caring for each other and helping without being asked.",
    tries: ["Help someone in the family with their job today.", "Make a card or a small treat for a neighbor.", "Make dua for a friend by name tonight."],
    asks: ["Who did you help this week, and who helped you?", "How can you welcome a new child in class?", "What makes someone a good friend?"],
  },
};

const pick = (list, turn) => list[((turn % list.length) + list.length) % list.length];

export function valueOfWeek({ value, note, turn }) {
  const { about, tries, asks } = AT_HOME[value];
  return { ...VALUES.find((v) => v.value === value), about, idea: note || pick(tries, turn), ask: pick(asks, turn) };
}
