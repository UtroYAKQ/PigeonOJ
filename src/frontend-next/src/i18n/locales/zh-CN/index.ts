import inbox from './inbox'
import app from './app'
import user from './user'
import home from './home'
import problems from './problems'
import admin from './admin'
import placeholder from './placeholder'
import problemSets from './problemSets'
import contests from './contests'
import teams from './teams'
import orgs from './orgs'
import community from './community'
import codes from './plaza'
import userEmailPicker from './userEmailPicker'

import adminHomework from './adminHomework'

export default {
  adminHomework,
  inbox,
  ...app,
  ...user,
  ...home,
  ...problems,
  ...problemSets,
  ...contests,
  ...teams,
  ...orgs,
  ...community,
  ...codes,
  ...userEmailPicker,
  ...admin,
  ...placeholder,
}
