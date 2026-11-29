import type { GlobalThemeOverrides } from 'naive-ui'

/**
 * 设计基调(继承 70.Config_Search_Ref 定稿):
 * 工业蓝主色 + 浅灰底暖白卡片;13px 基准、12px 表格;状态彩色只出现在小元素。
 */
export const themeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#2080f0',
    primaryColorHover: '#4098fc',
    primaryColorPressed: '#1060c9',
    primaryColorSuppl: '#4098fc',
    infoColor: '#2080f0',
    successColor: '#18a058',
    warningColor: '#f0a020',
    errorColor: '#d03050',
    borderRadius: '3px',
    fontSize: '13px',
    fontSizeMedium: '13px',
    fontSizeSmall: '12px',
    fontSizeLarge: '14px',
    bodyColor: '#e9edf2',
    cardColor: '#fbfcfd',
    borderColor: '#e2e8f0',
    dividerColor: '#e2e8f0',
    textColorBase: '#1f2225',
    textColor1: '#1f2225',
    textColor2: '#3a3f45',
  },
  DataTable: {
    fontSizeSmall: '12px',
    fontSizeMedium: '13px',
    ThPaddingSmall: '5px 8px',
    TdPaddingSmall: '5px 8px',
    ThPaddingMedium: '6px 10px',
    TdPaddingMedium: '6px 10px',
    ThColor: '#eef3f8',
    ThTextColor: '#4a5561',
    ThFontWeight: '600',
    TdColorStriped: '#f6f8fb',
    TdColorHover: '#eaf2fc',
    borderColor: '#e2e8f0',
  },
  Menu: {
    itemHeightSmall: '32px',
    fontSizeSmall: '13px',
    colorInverted: 'transparent',
    itemColorInverted: 'transparent',
    itemColorHoverInverted: 'rgba(255,255,255,0.07)',
    itemTextColorInverted: '#aeb9c6',
    itemIconColorInverted: '#aeb9c6',
    itemTextColorActiveInverted: '#ffffff',
    itemIconColorActiveInverted: '#7cb8ff',
    itemColorActiveInverted: 'rgba(32,128,240,0.28)',
    itemColorActiveHoverInverted: 'rgba(32,128,240,0.34)',
    groupTextColorInverted: '#6b7684',
    arrowColorInverted: '#aeb9c6',
  },
  Card: {
    paddingSmall: '12px 14px',
    borderColor: '#e2e8f0',
  },
}
