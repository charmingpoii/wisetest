import { Radio } from 'antd';

interface VisibilityRadioProps {
  value?: string;
  onChange?: (event: unknown) => void;
  canManageSystem?: boolean;
}

export default function VisibilityRadio({
  value,
  onChange,
  canManageSystem = false,
}: VisibilityRadioProps) {
  return (
    <Radio.Group
      value={value}
      onChange={onChange}
      optionType="button"
      buttonStyle="solid"
      options={[
        { label: '私有', value: 'private' },
        { label: '公开', value: 'public' },
        ...(canManageSystem ? [{ label: '系统', value: 'system' }] : []),
      ]}
    />
  );
}
