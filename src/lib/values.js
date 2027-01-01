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
