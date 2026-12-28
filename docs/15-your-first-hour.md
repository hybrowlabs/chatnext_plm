# Your first hour

This page takes you from an ERPNext site to one released change that is back in ERPNext. It uses sample parts, so
your own Items keep their revision. Labels that you see on the screen are in **bold**.

You need:

- an ERPNext v16 site, set up, with the [app installed](../README.md#install)
- a user with the role System Manager
- a second person. Nobody can approve a change that they raised.
- two email addresses that do not have a user yet, one for the engineer and one for the manager

## 1. Set up the site (System Manager, about 40 minutes)

1. Open `/plm/admin` and press **Continue setup**.
2. On **Check the site**, correct each line that says **Fix this**, then press **Check again**. Lines that say
   **Check** can wait. Press **Next: choose a setup**.
3. On **Choose a setup**, find **Small team** and press **Choose**. Then press **Save and continue**.
4. On **Bring in data**, press **See what is added**. The question shows how many parts and BOMs come from your
   Items. Press **Create parts**. Press **Refresh** until you see **Latest run, parts added**.
5. On the same page, press **Load samples** and confirm. Then press **Next: invite people**.
6. On **Invite people**, enter the name and email address of the engineer. For **What they do**, choose
   **PLM Engineer**, then press **Add a person**. Do the same for the manager, with **PLM Manager**.
7. Press **Invite and continue**. If the site has no outgoing email, the button says **Create users and continue**.
   Then press **Open the user list**, open each user and set a password.
8. Press **Finish setup**.

## 2. Raise a change (engineer, about 10 minutes)

The page `/plm/first-change` shows the six steps, whose turn it is and the button for the next one. Come back to it
after each step. The home page of the engineer and of the manager has the button **Open the guide**, which leads there.

1. Sign in as the engineer and open `/plm/first-change`. Press **Open the part**, then **New revision**. Leave the new
   revision as it is. Do not press **Submit for Review**, because the change takes the revision along.
2. Open `/plm/first-change` again and press **Raise the change**.
3. Enter a **Title** and a **Reason**. For **Change type**, choose **Design Change**. The manager can approve this
   type.
4. Press **Submit for approval**.

## 3. Approve and release it (manager, about 5 minutes)

1. Sign in as the manager and open `/plm/first-change`. Press **Review the change**, then **Approve**.
2. Open `/plm/first-change` again and press **Open the release**, then **Release now**. Confirm with **Release**.

## 4. See it in ERPNext (System Manager)

1. Open `/plm/first-change`. When the last step is done, press **Open the Item**.
2. The Item `SAMPLE-0002` shows **PLM Revision** B.

If the step says that ERPNext did not accept the update, open `/plm/sync-log`. It shows the reason.

## After the first hour

- To delete the sample data, open `/plm/setup?step=data` and press **Remove samples**. The part `SAMPLE-0002`, its Item
  and your first change stay, because a released change is part of your records.
- Your own parts start at the page `/plm/parts`.
- The [user guide](08-user-guide.md) explains each role, the rules and the settings.
