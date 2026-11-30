import { BrandEmblem } from "./kit/BrandEmblem";
import { Icon, type IconName } from "./kit/Icon";

type LegacyInterviewIconName =
  | "brand"
  | "chat"
  | "folder"
  | "target"
  | "settings"
  | "plus"
  | "panel"
  | "chart"
  | "moon"
  | "sun"
  | "chevron"
  | "model"
  | "user"
  | "memory";

/** Legacy icon adapter delegating to BrandEmblem and unified Icon kit. */
export function InterviewIcon({
  name,
  size = 18,
}: {
  name: LegacyInterviewIconName;
  size?: number;
}) {
  if (name === "brand") {
    return <BrandEmblem size={size} />;
  }
  const iconName: IconName = name;
  return <Icon name={iconName} size={size} />;
}
