# ft_list_remove_if

Fichiers à rendre : `ft_list_remove_if.c`
Autorisé : `free`

Écrivez une fonction `ft_list_remove_if` qui supprime de la liste passée
en paramètre tout élément dont la donnée est "égale" à la donnée de
référence.

Prototype :

    void ft_list_remove_if(t_list **begin_list, void *data_ref, int (*cmp)());

`cmp` prend deux `void *` et retourne 0 quand les deux paramètres sont
égaux.

Le fichier `ft_list.h` vous est fourni (il est déposé dans votre dossier de rendu).
Incluez-le (`#include "ft_list.h"`), vous n'avez pas à le rendre. Il contient :

    typedef struct      s_list
    {
        struct s_list   *next;
        void            *data;
    }                   t_list;
